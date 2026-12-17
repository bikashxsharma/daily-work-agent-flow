#!/usr/bin/env python3.11
"""Install owned symlinks; optionally archive pre-existing review skills."""
import argparse
import os
from pathlib import Path
import uuid

ROOT = Path(__file__).resolve().parents[1]
LEGACY_SKILLS = ('feature-discovery', 'feature-plan', 'feature-implement',
                 'feature-review', 'feature-delivery', 'quick-fix')
LEGACY_AGENTS = ('dw-discovery.toml', 'dw-explorer.toml', 'dw-remediator.toml')
LEGACY_PROFILES = ('dw-discovery.config.toml', 'dw-delivery.config.toml')


def links(home, codex_home):
    return ([(p, home / '.agents/skills' / p.name) for p in sorted((ROOT / 'skills').iterdir()) if p.is_dir()]
            + [(p, codex_home / 'agents' / p.name) for p in sorted((ROOT / 'agents').glob('*.toml'))]
            + [(p, codex_home / p.name) for p in sorted((ROOT / 'profiles').glob('*.config.toml'))]
            + [(ROOT / 'scripts/work.py', home / '.local/bin/work')])


def install(pairs, apply=False, uninstall=False):
    # Preflight every destination before the first mutation.
    for source, target in pairs:
        if target.is_symlink() and target.resolve() == source.resolve():
            continue
        if not uninstall and (target.exists() or target.is_symlink()):
            raise ValueError(f'Conflict; preserved existing destination: {target}')
    created = []
    try:
        for source, target in pairs:
            owned = target.is_symlink() and target.resolve() == source.resolve()
            action = 'remove' if uninstall and owned else 'keep' if owned else 'skip' if uninstall else 'link'
            print(f'{action}: {target} -> {source}')
            if apply and action == 'link':
                target.parent.mkdir(parents=True, exist_ok=True)
                target.symlink_to(source, target_is_directory=source.is_dir())
                created.append((source, target))
            elif apply and action == 'remove':
                target.unlink()
    except OSError:
        for source, target in reversed(created):
            if target.is_symlink() and target.resolve() == source.resolve():
                target.unlink()
        raise


def restore_review(home, backup, apply=False):
    """Restore an explicitly chosen archive without overwriting user-owned skills."""
    archive_root = (home / '.agents/retired-skills').resolve()
    backup = backup.resolve()
    if backup.parent != archive_root or not backup.name.startswith('review-unified-'):
        raise ValueError('Choose a review-unified archive inside ~/.agents/retired-skills')
    moves = []
    for source in backup.iterdir():
        if source.name not in ('review', 'review-bugbot', 'review-security'):
            raise ValueError('Unexpected archive entry: ' + source.name)
        target = home / '.agents/skills' / source.name
        owned = target.is_symlink() and target.resolve() == ROOT / 'skills' / source.name
        if (target.exists() or target.is_symlink()) and not owned:
            raise ValueError('Preserved existing destination: ' + str(target))
        moves.append((source, target, owned))
    for source, target, owned in moves:
        print(f'restore: {source} -> {target}')
        if apply:
            if owned:
                target.unlink()
            source.rename(target)


def retire_legacy_links(home, codex_home, apply=False):
    """Remove only links owned by the retired six-skill layout."""
    old = ([(ROOT / 'skills' / name, home / '.agents/skills' / name)
            for name in LEGACY_SKILLS]
           + [(ROOT / 'agents' / name, codex_home / 'agents' / name)
              for name in LEGACY_AGENTS]
           + [(ROOT / 'profiles' / name, codex_home / name)
              for name in LEGACY_PROFILES])
    for source, target in old:
        if target.is_symlink() and target.resolve() == source.resolve():
            print(f'retire: {target} -> {source}')
            if apply:
                target.unlink()


def unify_review_skills(home, apply=False):
    """Archive existing review variants outside skill discovery before linking ours."""
    skills = home / '.agents/skills'
    current_source = ROOT / 'skills/review'
    names = ('review', 'review-bugbot', 'review-security')
    targets = []
    for name in names:
        target = skills / name
        if name == 'review' and target.is_symlink() and target.resolve() == current_source:
            continue
        if target.exists() or target.is_symlink():
            targets.append(target)
    if not targets:
        return None
    backup = home / '.agents/retired-skills' / ('review-unified-' + uuid.uuid4().hex[:8])
    for target in targets:
        print(f'archive: {target} -> {backup / target.name}')
    if apply:
        backup.mkdir(parents=True)
        for target in targets:
            target.rename(backup / target.name)
    return backup


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true', help='Otherwise only display the changes')
    parser.add_argument('--uninstall', action='store_true', help='Remove only exact links owned by this setup')
    parser.add_argument('--unify-review', action='store_true',
                        help='Archive pre-existing review variants before installing this workflow')
    parser.add_argument('--restore-review', type=Path, help='Restore a selected archived review directory')
    parser.add_argument('--home', type=Path, default=Path.home(), help='For isolated installation tests')
    parser.add_argument('--codex-home', type=Path)
    args = parser.parse_args()
    codex_home = args.codex_home or Path(os.environ.get('CODEX_HOME', str(args.home / '.codex')))
    try:
        home = args.home.resolve()
        codex_home = codex_home.resolve()
        if args.restore_review:
            restore_review(home, args.restore_review, args.apply)
            raise SystemExit(0)
        pairs = links(home, codex_home)
        if args.unify_review and not args.uninstall:
            # Check every other destination before archiving anything.
            for source, target in pairs:
                if target == home / '.agents/skills/review':
                    continue
                if target.is_symlink() and target.resolve() == source.resolve():
                    continue
                if target.exists() or target.is_symlink():
                    raise ValueError(f'Conflict; preserved existing destination: {target}')
            unify_review_skills(home, args.apply)
            if not args.apply:
                print(f'link after archive: {home / ".agents/skills/review"}')
                pairs = [(source, target) for source, target in pairs
                         if target != home / '.agents/skills/review']
        install(pairs, args.apply, args.uninstall)
        retire_legacy_links(home, codex_home, args.apply)
    except (ValueError, OSError) as exc:
        parser.exit(1, str(exc) + '\n')
