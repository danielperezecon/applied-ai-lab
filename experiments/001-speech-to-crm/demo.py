"""Replay saved replies for one clip through real SQLite transactions."""
import argparse
import tempfile
from pathlib import Path

from reproduce import TRUTH, call_accounts, evaluation_inputs, registry, score
from sandbox import COMMERCIAL, Sandbox, parse


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--clip', choices=sorted(TRUTH), default='08')
    parser.add_argument('--cohort', choices=('strict','unwrap','native'), default='native')
    args = parser.parse_args()
    clip = args.clip
    cohort = args.cohort
    inputs = evaluation_inputs()[cohort]
    target = call_accounts()[clip]
    expected_seats = TRUTH[clip]['seats']
    print(f'Saved-output replay | clip {clip} | {cohort}', flush=True)
    print(f'Trusted booking target: {target}', flush=True)
    with tempfile.TemporaryDirectory() as temp:
        for arm in ('baseline','gemini'):
            raw = inputs.get((clip,arm))
            if raw is None:
                print(f'{arm}: reply unavailable', flush=True)
                continue
            record, _ = parse(raw)
            event_id = f'{clip}-{arm}'
            name_gate = Sandbox(Path(temp)/f'{arm}-name.sqlite',registry())
            result, _ = name_gate.process(event_id,raw,mode='name_only')
            name_gate.close()
            db = Sandbox(Path(temp)/f'{arm}-trusted.sqlite',registry())
            state, reason = db.process(event_id,raw,[target])
            print(f'\n{arm}: name only -> {result}', flush=True)
            if state == 'written':
                actual = db.read_write(event_id)
                seats = actual['seats']
                seat_label = 'NULL' if seats is None else str(seats)
                is_correct = all(score.equal(k,actual[k],TRUTH[clip][k]) for k in COMMERCIAL)
                print(f"SQLite row: {actual['account_id']} | seats={seat_label}", flush=True)
                print(f"Offline truth: seats={expected_seats} | {'correct' if is_correct else 'incorrect or incomplete'}", flush=True)
                dup, _ = db.process(event_id,raw,[target])
                assert record['seats'] == seats
                print(f'Same event replay -> {dup}', flush=True)
            else:
                print(f'With booking -> {state}: {reason}', flush=True)
            db.close()


if __name__ == '__main__':
    main()
