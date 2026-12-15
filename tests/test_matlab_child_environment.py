"""Optional real MATLAB check of GUI heap scoping and subprocess inheritance."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


MATLAB = os.environ.get('MORSTORM_MATLAB', '')
OPTIONS = ('JAVA_TOOL_OPTIONS', '_JAVA_OPTIONS', 'JDK_JAVA_OPTIONS')


@unittest.skipUnless(MATLAB and Path(MATLAB).is_file(),
                     'Set MORSTORM_MATLAB for the real MATLAB child-environment check')
class MatlabChildEnvironment(unittest.TestCase):
    def test_child_budget_does_not_change_matlab_environment(self):
        package = Path(__file__).resolve().parents[1]/'MorSTORM-dual'/'matlab'
        inherited = {
            'JAVA_TOOL_OPTIONS': '-Dmorstorm.parent=unchanged',
            '_JAVA_OPTIONS': '-Dmorstorm.parentAux=unchanged',
            'JDK_JAVA_OPTIONS': '-Dmorstorm.parentJdk=unchanged',
        }
        desired = {
            'JAVA_TOOL_OPTIONS': '-Xmx128m -Dmorstorm.child=external',
            '_JAVA_OPTIONS': '',
            'JDK_JAVA_OPTIONS': '',
        }
        with TemporaryDirectory() as directory:
            root = Path(directory)
            child = root/'inspect_environment.py'
            child.write_text(
                "import json,os,pathlib,subprocess,sys\n"
                "keys=('JAVA_TOOL_OPTIONS','_JAVA_OPTIONS','JDK_JAVA_OPTIONS')\n"
                "result={key:os.environ.get(key) for key in keys}\n"
                "code='import json,os; print(json.dumps({key:os.environ.get(key) for key in '+repr(keys)+'}))'\n"
                "result['grandchild']=json.loads(subprocess.check_output([sys.executable,'-c',code],text=True))\n"
                "pathlib.Path(sys.argv[1]).write_text(json.dumps(result))\n",
                encoding='utf-8')
            script = root/'check_child_environment.m'
            script.write_text(
                "addpath(getenv('MORSTORM_TEST_PACKAGE'));\n"
                "names = {'JAVA_TOOL_OPTIONS','_JAVA_OPTIONS','JDK_JAVA_OPTIONS'};\n"
                "before = cell(size(names));\n"
                "for k=1:numel(names), before{k} = getenv(names{k}); end\n"
                "morstorm.process({getenv('MORSTORM_TEST_PYTHON'),getenv('MORSTORM_TEST_CHILD_SCRIPT'), ...\n"
                "    getenv('MORSTORM_TEST_CHILD_OUTPUT')},getenv('MORSTORM_TEST_LOG'),30);\n"
                "after = cell(size(names));\n"
                "for k=1:numel(names), after{k} = getenv(names{k}); end\n"
                "record = struct(); record.before = before; record.after = after;\n"
                "handle = fopen(getenv('MORSTORM_TEST_PARENT_OUTPUT'),'w');\n"
                "assert(handle>=0); fprintf(handle,'%s',jsonencode(record)); fclose(handle);\n",
                encoding='utf-8')
            for scoped in (False, True):
                with self.subTest(scoped=scoped):
                    env = os.environ.copy()
                    env.update(inherited)
                    env.update(
                        MORSTORM_TEST_PACKAGE=str(package),
                        MORSTORM_TEST_PYTHON=sys.executable,
                        MORSTORM_TEST_CHILD_SCRIPT=str(child),
                        MORSTORM_TEST_CHILD_OUTPUT=str(root/'child.json'),
                        MORSTORM_TEST_PARENT_OUTPUT=str(root/'parent.json'),
                        MORSTORM_TEST_LOG=str(root/'child.log'),
                        MORSTORM_TEST_SCRIPT=str(script),
                    )
                    env['MORSTORM_CHILD_JAVA_MEMORY'] = '1' if scoped else ''
                    for key, value in desired.items():
                        env['MORSTORM_CHILD_'+key] = value
                    subprocess.run([MATLAB, '-batch', "run(getenv('MORSTORM_TEST_SCRIPT'))"],
                                   env=env, check=True, capture_output=True, text=True, timeout=180)
                    parent = json.loads((root/'parent.json').read_text())
                    self.assertEqual(parent['before'], [inherited[key] for key in OPTIONS])
                    self.assertEqual(parent['after'], [inherited[key] for key in OPTIONS])
                    actual = json.loads((root/'child.json').read_text())
                    expected = {key: value or None for key, value in (desired if scoped else inherited).items()}
                    self.assertEqual({key:actual[key] for key in OPTIONS}, expected)
                    self.assertEqual(actual['grandchild'], expected)


if __name__ == '__main__':
    unittest.main()
