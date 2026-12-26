"""Generate a collection summary from actual local manifest entries."""
from collections import Counter
from config import P, load_manifest

def main():
    rows = load_manifest()
    good = [r for r in rows if r.get('status') == 'downloaded']
    stations = Counter(r['station'] for r in good)
    topics = Counter(r['topic'] for r in good)
    lines = ['# Radio collection results', '',
             f"{len(good)} downloaded recordings from {len(stations)} stations; "
             f"{sum(r.get('duration_seconds', 0) for r in good)/3600:.2f} hours.", '',
             'Statuses: ' + ', '.join(f'{k}: {v}' for k, v in Counter(r.get('status', 'unknown') for r in rows).items()), '',
             'Topics: ' + ', '.join(f'{k}: {v}' for k, v in topics.items()), '',
             '| Station | Topic | Title | Minutes |', '| --- | --- | --- | ---: |']
    for r in good:
        cells = [r['station'], r['topic'], r.get('title', ''), f"{r['duration_seconds']/60:.1f}"]
        lines.append('| ' + ' | '.join(str(c).replace('|', '/').replace('\n', ' ') for c in cells) + ' |')
    lines += ['', 'See manifest.json for source attribution, hashes and file paths. '
              'Collection success does not establish transcript accuracy. '
              'Automatic transcripts require listening review.']
    target = P / 'RESULTS.md'
    target.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(target)

if __name__ == '__main__':
    main()
