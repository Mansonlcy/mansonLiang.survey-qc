"""Version evidence-backed QC lessons in an explicitly chosen local project directory."""
import argparse
import json
import re
from pathlib import Path

from survey_qc import fingerprint, read, required

KEY = re.compile(r'[a-z0-9][a-z0-9-]{0,63}\Z')
FIELDS = ('project', 'lesson_id', 'scope', 'source', 'evidence', 'counterexample', 'next_check', 'validation')


def check_id(value):
    if not isinstance(value,str) or not KEY.fullmatch(value):
        raise ValueError('Project and lesson IDs must use lowercase letters, digits or hyphens.')


def verify(note):
    required(note, FIELDS)
    for field in ('project','lesson_id'):
        check_id(note[field])
    if note.get('status') not in ('trial','adopted','retired'):
        raise ValueError('Set status to trial, adopted or retired.')
    rev=note.get('revision')
    if type(rev) is not int or not 1 <= rev <= 999999:
        raise ValueError('Supply a positive integer revision up to 999999.')
    parent=note.get('previous_sha256')
    if rev==1:
        if parent is not None:
            raise ValueError('The first revision has no previous SHA.')
    elif not isinstance(parent,str) or not re.fullmatch('[0-9a-f]{64}',parent):
        raise ValueError('Supply the previous version digest for this update.')


def history(root, project):
    check_id(project)
    folder=root/project
    latest={}
    for path in sorted(folder.glob('*.json')):
        note=read(path)
        verify(note)
        key=note['lesson_id']
        expected=key+'.'+format(note['revision'],'06d')+'.json'
        prev=latest.get(key)
        if (path.name!=expected or note['project']!=project or
            note['revision']!=(prev['revision']+1 if prev else 1) or
            note.get('previous_sha256')!=(fingerprint(prev) if prev else None)):
            raise ValueError('Broken history at '+path.name)
        latest[key]=note
    return latest


def remember(root, note):
    verify(note)
    old=history(root,note['project']).get(note['lesson_id'])
    same=old is not None and old==note
    if same:
        return fingerprint(old)
    if note['revision']!=(old['revision']+1 if old else 1) or note.get('previous_sha256')!=(fingerprint(old) if old else None):
        raise ValueError('Stale lesson update. Recall current revision first.')
    folder=root/note['project']
    folder.mkdir(exist_ok=True,parents=True)
    path=folder/(note['lesson_id']+'.'+format(note['revision'],'06d')+'.json')
    data=json.dumps(note,ensure_ascii=False,indent=2,allow_nan=False)+'\n'
    # Link a complete file atomically. Concurrent editors cannot overwrite a revision.
    from tempfile import NamedTemporaryFile
    import os
    tmp=None
    try:
        with NamedTemporaryFile(mode='w',encoding='utf-8',dir=folder,delete=False) as stream:
            tmp=Path(stream.name)
            stream.write(data)
        os.link(tmp,path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
    return fingerprint(note)


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    sub=cli.add_subparsers(dest='command',required=True)
    a=sub.add_parser('remember')
    a.add_argument('root',type=Path)
    a.add_argument('lesson',type=Path)
    b=sub.add_parser('recall')
    b.add_argument('root',type=Path)
    b.add_argument('project')
    args=cli.parse_args()
    try:
        if args.command=='remember':
            print(remember(args.root,read(args.lesson)))
        else:
            notes=history(args.root,args.project)
            print(json.dumps([dict(lesson=n,sha256=fingerprint(n)) for n in notes.values()
                              if n['status']!='retired'],ensure_ascii=False,indent=2))
    except (ValueError,OSError,KeyError,TypeError) as err:
        cli.exit(2,str(err)+'\n')


if __name__=='__main__':
    main()
