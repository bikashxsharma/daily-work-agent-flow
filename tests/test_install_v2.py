import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from install import install, restore_review, unify_review_skills


class InstallV2Tests(unittest.TestCase):
    def test_partial_install_rolls_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sources = [root / 'a', root / 'b']
            for source in sources:
                source.write_text('source')
            targets = [root / 'x', root / 'y']
            original = Path.symlink_to
            def fail_second(target, *args, **kwargs):
                if target == targets[1]:
                    raise OSError('simulated disk failure')
                return original(target, *args, **kwargs)
            with patch.object(Path, 'symlink_to', fail_second):
                with self.assertRaises(OSError):
                    install(list(zip(sources, targets)), apply=True)
            self.assertFalse(targets[0].is_symlink())
            self.assertEqual(sources[0].read_text(), 'source')

    def test_uninstall_preserves_foreign_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, foreign, owned = root / 'source', root / 'foreign', root / 'owned'
            source.write_text('a')
            foreign.write_text('user')
            owned.symlink_to(source)
            install([(source, foreign), (source, owned)], apply=True, uninstall=True)
            self.assertEqual(foreign.read_text(), 'user')
            self.assertFalse(owned.is_symlink())

    def test_archive_restore_and_conflict(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            skill = home / '.agents/skills/review'
            skill.mkdir(parents=True)
            (skill / 'SKILL.md').write_text('user content')
            backup = unify_review_skills(home, apply=True)
            restore_review(home, backup, apply=False)
            self.assertFalse(skill.exists())
            restore_review(home, backup, apply=True)
            self.assertEqual((skill / 'SKILL.md').read_text(), 'user content')
            with self.assertRaises(ValueError):
                restore_review(home, home, apply=True)


if __name__ == '__main__':
    unittest.main()
