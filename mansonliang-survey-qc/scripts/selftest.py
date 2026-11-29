"""Exercise the distributed command-line tools on fictional survey records."""
from argparse import ArgumentParser
from pathlib import Path
import json
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / 'assets'
TOOLS = ROOT / 'scripts'


def run(script, *args, succeeds=True):
    result = subprocess.run([sys.executable, '-B', str(TOOLS / script), *map(str, args)],
                            cwd=tempfile.gettempdir(), capture_output=True, text=True, check=False)
    if (result.returncode == 0) != succeeds:
        raise RuntimeError(f'{script} exited {result.returncode}\n{result.stderr}')


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--model-dir', type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        cli = 'survey_qc.py'
        batch = work/'batch.json'
        candidates = work/'candidates.json'
        frozen = work/'frozen.json'
        score = work/'score.json'
        run(cli, 'prepare', ASSETS/'tool-answers.csv', batch, '--roster', ASSETS/'tool-roster.csv')
        run(cli, 'screen', batch, candidates, '--recall-slots',
            'first_video', 'more_video', 'first_image', 'more_image', 'assistant', '--near', '.85')
        found = read(candidates)
        types = {c['kind'] for c in found['candidates']}
        expected = {'same_context_exact', 'within_person_cross_question', 'shared_interview_fragment',
                    'ordered_recall', 'similar_wording'}
        if types != expected or found['blank_records'] != 1:
            raise AssertionError(found)
        closures = work/'closures.json'
        closed = [{'candidate_id': c['candidate_id'], 'resolution': 'local_issue', 'reason': 'Synthetic review for coverage test',
                   'evidence': c['members'][0]} for c in found['candidates']]
        closures.write_text(json.dumps(closed[1:]))
        run(cli, 'freeze', batch, ASSETS/'tool-decisions.csv', frozen, '--version', 'synthetic-1',
            '--screen', candidates, '--closures', closures, succeeds=False)
        closures.write_text(json.dumps(closed))
        run(cli, 'freeze', batch, ASSETS/'tool-decisions.csv', frozen, '--version', 'synthetic-1',
            '--screen', candidates, '--closures', closures)
        run(cli, 'compare', frozen, ASSETS/'tool-reference.csv', score)
        result = read(score)
        if result['direct_exclusion_recall']['value'] != .5 or result['unlabelled_cases'] != ['demo-c']:
            raise AssertionError(result)
        run(cli, 'freeze', batch, ASSETS/'tool-decisions.csv', frozen, '--version', 'synthetic-2', succeeds=False)
        changed = read(frozen)
        changed['decisions'][0]['decision'] = 'retain'
        altered = work/'altered.json'
        altered.write_text(json.dumps(changed))
        run(cli, 'compare', altered, ASSETS/'tool-reference.csv', work/'broken.json', succeeds=False)
        if args.model_dir:
            vectors, neighbors = work/'vectors.json', work/'neighbors.json'
            long_batch = read(batch)
            long_row = dict(long_batch['records'][0], response_id='demo-a.long', question_id='long',
                            answer_text='An English sentence with several ordinary words. ' * 100)
            long_batch['records'].append(long_row)
            extended = work/'extended.json'
            extended.write_text(json.dumps(long_batch))
            run('embed_responses.py', extended, vectors, '--model-dir', args.model_dir.resolve())
            run('retrieve_neighbors.py', vectors, neighbors)
            v = read(vectors)
            row = next(r for r in v['records'] if r['response_id'] == 'demo-a.long')
            if not row['embedding_chunked'] or sum(c['token_end']-c['token_start'] for c in row['embedding_chunks']) != row['embedding_token_count']:
                raise AssertionError('Long answer token coverage')
            pairs = read(neighbors)['pairs']
            if not any(p['cross_language'] for p in pairs) or v['coverage']['not_embedded_records'] != 1:
                raise AssertionError('Semantic search coverage')
            print('Optional local CPU semantic pipeline passed.')
    print('Offline preparation, five retrieval modes, frozen scoring and error cases passed.')


if __name__ == '__main__':
    main()
