"""Recompute the original, diagnostic and native experiment from unedited replies."""
import argparse
import csv
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import score
from sandbox import COMMERCIAL, Sandbox, parse

ROOT = Path(__file__).resolve().parent
SAVED = ROOT / 'replies'
RESULTS = ROOT / 'results'
TRUTH = {r['id']: r['truth'] for r in json.loads((ROOT / 'fixtures.json').read_text())}
FENCE = re.compile(r'\s*`{3}(?:json)?\s*\n(.*?)\n\s*`{3}\s*', re.I | re.S)
ARMS = ('gemini', 'baseline', 'oracle')


def rows(path):
    with path.open(newline='') as source:
        return list(csv.DictReader(source))


def save_csv(path, records):
    with path.open('w', newline='') as target:
        writer = csv.DictWriter(target, fieldnames=records[0].keys())
        writer.writeheader()
        writer.writerows(records)


def parsed_object(raw):
    try:
        record = json.loads(raw)
    except ValueError:
        return None
    return record if isinstance(record, dict) else None


def score_row(case, arm, raw):
    record = parsed_object(raw)
    strict_valid = record is not None
    record = record if strict_valid else {}
    valid, _ = parse(raw)
    checks = score.score(TRUTH[case], record)
    return dict(id=case, arm=arm, valid_json=int(strict_valid), valid_write_schema=int(valid is not None),
                exact_record=int(all(checks.values()) and set(record) == set(score.FIELDS)),
                correct_fields=sum(checks.values()), commercial_fields=sum(checks[k] for k in COMMERCIAL),
                all_commercial=int(all(checks[k] for k in COMMERCIAL)),
                **{f'{k}_correct': int(v) for k,v in checks.items()})


def evaluation_inputs():
    original = {(r['id'], r['arm']): r['record_json'] for r in rows(SAVED / 'runs.csv')}
    unwrapped = {}
    for key, raw in original.items():
        wrapper = FENCE.fullmatch(raw)
        unwrapped[key] = wrapper[1] if wrapper else raw
    native_path = SAVED / 'native_replies.json'
    native = {(r[0],r[1]): r[6] for r in json.loads(native_path.read_text())} if native_path.exists() else {}
    assert len(original) == 36
    return {'strict': original, 'unwrap': unwrapped, 'native': native}


def registry():
    return {r['account_id']:r['name'] for r in rows(ROOT / 'data/accounts.csv')}


def call_accounts():
    return {r['clip']:r['account_id'] for r in rows(ROOT / 'data/call_context.csv')}


def workflow(arms, destination):
    account_ids = call_accounts()
    audit = []
    for cohort, inputs in arms.items():
        if not inputs:
            continue
        for arm in ARMS:
            for policy in ('name_only', 'trusted_context'):
                sb = Sandbox(destination / f'{cohort}_{arm}_{policy}.sqlite', registry())
                for (case, input_arm), raw in sorted(inputs.items()):
                    if input_arm != arm:
                        continue
                    event = f'{arm}-{case}'
                    disposition, reason = sb.process(event, raw, [account_ids[case]], policy)
                    write = sb.read_write(event)
                    correct_count = sum(score.equal(k, write[k], TRUTH[case][k]) for k in COMMERCIAL) if write else None
                    correct_write = (correct_count == len(COMMERCIAL) and write['account_id'] == account_ids[case]) if write else None
                    audit.append(dict(cohort=cohort, arm=arm, mode=policy, id=case,
                                      status=disposition, reason=reason,
                                      expected_account_id=account_ids[case],
                                      actual_account_id=write['account_id'] if write else None,
                                      correct_write=correct_write, correct_comm_fields_written=correct_count,
                                      **{f'written_{k}': write[k] if write else None for k in COMMERCIAL}))
                sb.close()
    return audit


def stress(destination):
    sb = Sandbox(destination / 'stress.sqlite', registry())
    independently_authored_input = dict(company='Nexavelle Group', seats=44, budget_eur=9000,
                                       commitment_date='2027-04-08', commitment='hold follow-up call')
    expected_fields = {k: independently_authored_input[k] for k in COMMERCIAL}
    plan = json.loads((ROOT / 'data/stress_plan.json').read_text())
    actual = []
    for case in plan:
        event = case.get('event_id', case['id'])
        raw = case.get('raw', json.dumps({**independently_authored_input, **case.get('override', {})}))
        status, reason = sb.process(event, raw, case['context'])
        write = sb.read_write(event) if status == 'written' else None
        correct = (write['account_id'] == 'AC-684' and all(write[k] == expected_fields[k] for k in COMMERCIAL)) if write else None
        assert (status, reason, correct) == (case['expected'], case['reason'], case['correct']), case
        actual.append(dict(id=case['id'], status=status, reason=reason, correct_write=correct))
    assert sb.db.execute('SELECT count(*) FROM updates').fetchone() == (2,)
    assert sb.db.execute('SELECT count(*) FROM attempts').fetchone() == (len(plan),)
    assert sb.read_write('one-delivery')['seats'] == 44
    sb.close()
    return actual


def aggregate_workflow(audit):
    summary = []
    for cohort in sorted({r['cohort'] for r in audit}):
        for mode in ('name_only', 'trusted_context'):
            for arm in (*ARMS, 'speech_combined'):
                trials = [r for r in audit if r['cohort'] == cohort and r['mode'] == mode
                          and (r['arm'] == arm or (arm == 'speech_combined' and r['arm'] != 'oracle'))]
                written = [r for r in trials if r['status'] == 'written']
                correct = sum(r['correct_write'] for r in written)
                review = sum(r['status'] == 'review' for r in trials)
                summary.append(dict(cohort=cohort, mode=mode, arm=arm, events=len(trials), correct=correct,
                                    incorrect=len(written)-correct, blocked=review, review=review,
                                    review_rate=review/len(trials) if trials else None,
                                    commercial_correct_written=sum(r['correct_comm_fields_written'] for r in written),
                                    commercial_fields_written=len(COMMERCIAL)*len(written)))
    return summary


def reproduce(destination):
    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as work:
        run_copy = Path(work) / 'runs.csv'
        shutil.copyfile(SAVED / 'runs.csv', run_copy)
        subprocess.run([sys.executable, str(ROOT / 'score.py'), str(run_copy)], check=True, capture_output=True)
        assert (Path(work) / 'scored.csv').read_bytes() == (RESULTS / 'scored.csv').read_bytes()
    inputs = evaluation_inputs()
    details = []
    for method, raw_rows in inputs.items():
        for (case, arm), raw in sorted(raw_rows.items()):
            details.append({'method':method, **score_row(case,arm,raw)})
    original_diagnostic = {(r['id'],r['arm']): r for r in rows(RESULTS / 'posthoc_unwrap_scored.csv')}
    for row in details:
        if row['method'] == 'unwrap':
            old = original_diagnostic[row['id'],row['arm']]
            assert row['exact_record'] == int(old['exact_record'])
            assert row['correct_fields'] == int(old['field_correct'])
            assert row['all_commercial'] == int(old['other_four'])
    save_csv(destination / 'model_comparison_by_case.csv', details)
    stats = []
    for method in inputs:
        for arm in ARMS:
            sr = [r for r in details if r['method']==method and r['arm']==arm]
            stats.append(dict(method=method,arm=arm,n=len(sr),expected=12,
                              **{k:sum(r[k] for r in sr) for k in ('valid_json','valid_write_schema','exact_record',
                                  'correct_fields','commercial_fields','all_commercial','company_correct')}))
    audit = workflow(inputs, destination)
    save_csv(destination / 'sandbox_events.csv', audit)
    save_csv(destination / 'sandbox_summary.csv', aggregate_workflow(audit))
    save_csv(destination / 'stress_results.csv', stress(destination))
    save_csv(destination / 'model_summary.csv', stats)
    print('Original scorer: byte-identical result')
    for row in stats:
        if row['n']:
            print(f"{row['method']:>7}  {row['arm']:>8}  JSON {row['valid_json']:2}/{row['n']}  exact {row['exact_record']:2}/{row['n']}")
    print('Predeclared stress checks: 11/11')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path,required=True,help='new output directory')
    args = parser.parse_args()
    if args.out.exists():
        parser.error('choose a new output directory')
    reproduce(args.out)


if __name__ == '__main__':
    main()
