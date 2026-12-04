import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'gui'))
import table_stages


class NativeFilterDiagnostics(unittest.TestCase):
    def fixture(self, root):
        fiji=root/'fiji'
        (fiji/'jars').mkdir(parents=True)
        (fiji/'plugins').mkdir()
        (fiji/'jars'/'ij-1.54p.jar').touch()
        (fiji/'plugins'/'Thunder_STORM.jar').touch()
        table=pd.DataFrame({'frame':[1,2], 'x_nm':[100.,101.], 'y_nm':[200.,201.],
                            'sigma [nm]':[100.,100.], 'intensity [photon]':[1000.,1000.],
                            'bkgstd [photon]':[1.,1.], 'uncertainty [nm]':[10.,10.]})
        pipeline=SimpleNamespace(__package__='native_test',read_localizations=Mock(return_value=
                                 SimpleNamespace(table=table,axes=['x_nm','y_nm'])))
        bridge=SimpleNamespace(_version=lambda _path:0,resource=lambda _name:root/'bridge.jar')
        source={'path':str(root/'source.csv'),'format':'thunderstorm','pixel_size_nm':100.}
        config={'parameter_preset':'ThunderSTORM','modules':['localize'],
                'morphology':{'fiji_dir':str(fiji)}}
        return table,pipeline,bridge,source,config

    def failure(self, root, stage, settings, native, *, timeout=None, success_without_marker=False):
        original,pipeline,bridge,source,config=self.fixture(root)
        config[stage]=settings
        before=original.copy(deep=True)
        def child(command, **kwargs):
            kwargs['stdout'].write('Picked up JAVA_TOOL_OPTIONS: -Xmx10g\n'+native+'\n')
            kwargs['stdout'].flush()
            if timeout is not None:
                raise subprocess.TimeoutExpired(command,timeout)
            if not success_without_marker:
                raise subprocess.CalledProcessError(1,command)
            return SimpleNamespace(returncode=0)
        with patch.object(table_stages,'import_module',return_value=bridge), \
                patch.object(table_stages.subprocess,'run',side_effect=child) as launch:
            with self.assertRaises(RuntimeError) as caught:
                table_stages.run(pipeline,stage,source,config,root)
        pd.testing.assert_frame_equal(original,before)
        self.assertEqual(launch.call_count,1)
        return str(caught.exception),root/(table_stages.stage_prefix(stage)+'-processing.log')

    def test_native_scalar_result_failure_reports_exact_formula_and_stage_in_both_groups(self):
        native=('cz.cuni.lf1.lge.ThunderSTORM.FormulaParser.FormulaParserException: '
                'Semantic error: result of filtering formula must be a vector of boolean values!')
        for stage,formula in (('pre_drift_postfit','2000'),('postfit','mean(intensity) > 2000')):
            with self.subTest(stage=stage),TemporaryDirectory() as directory:
                root=Path(directory)
                message,log=self.failure(root,stage,{'formula':formula},native)
                self.assertIn(table_stages.stage_prefix(stage)+': ThunderSTORM',message)
                self.assertIn(f'Filter expression: {formula!r}',message)
                self.assertIn('must be a vector of boolean values',message)
                text=log.read_text(encoding='utf-8')
                self.assertIn('Settings: '+json.dumps({'formula':formula},sort_keys=True),text)
                self.assertIn(f'action=filter formula=[{formula}]',text)
                self.assertIn('Imported ThunderSTORM columns:',text)
                self.assertIn('intensity [photon]',text)
                self.assertIn('Failed: RuntimeError:',text)

    def test_missing_column_and_out_of_memory_retain_native_causes_without_reclassifying(self):
        cases=(('FormulaParserException: Variable "missing" does not exist!',{'formula':'missing>2'}),
               ('java.lang.OutOfMemoryError: Java heap space',{'merge':True}),
               ('java.lang.IllegalArgumentException: Merge input failed',{'merge':True}))
        for native,settings in cases:
            with self.subTest(native=native),TemporaryDirectory() as directory:
                message,_=self.failure(Path(directory),'postfit',settings,native)
                self.assertIn(native,message)
                if not settings.get('formula'):
                    self.assertNotIn('Filter expression:',message)
                self.assertNotIn('must be a vector',message)

    def test_timeout_is_explicit_and_does_not_present_stale_native_error_as_cause(self):
        with TemporaryDirectory() as directory:
            message,log=self.failure(Path(directory),'pre_drift_postfit',{'formula':'intensity>0'},
                                     'FormulaParserException: unrelated earlier message',timeout=12)
            self.assertIn('timed out after 12 seconds',message)
            self.assertIn("Filter expression: 'intensity>0'",message)
            self.assertNotIn('Native error:',message)
            self.assertIn('timed out after 12 seconds',log.read_text(encoding='utf-8'))

    def test_missing_completion_marker_reports_native_error_or_generic_output_failure(self):
        for native in ('FormulaParserException: Missing comparison','plugin exited without a marker'):
            with self.subTest(native=native),TemporaryDirectory() as directory:
                message,_=self.failure(Path(directory),'pre_drift_postfit',{'formula':'intensity>0'},native,
                                       success_without_marker=True)
                self.assertIn('did not complete the expected output pre-drift.csv',message)
                if native.startswith('FormulaParserException:'):
                    self.assertIn(native,message)
                else:
                    self.assertNotIn('Native error:',message)

    def test_diagnostic_read_is_bounded_and_skips_java_environment_and_stack_frames(self):
        with TemporaryDirectory() as directory:
            root=Path(directory)
            path=root/'native.log'
            path.write_text('Picked up JAVA_TOOL_OPTIONS: -XX:+ExitOnOutOfMemoryError\n'
                            '\tat plugin.SomeError.run(SomeError.java:1)\n'
                            'java.lang.OutOfMemoryError: heap space\n',encoding='utf-8')
            self.assertEqual(table_stages._native_error(path),'java.lang.OutOfMemoryError: heap space')
            path.write_bytes(b'x'*65536+b'\nFormulaParserException: outside bounded prefix\n')
            self.assertIsNone(table_stages._native_error(path))
            self.assertIsNone(table_stages._native_error(root/'absent.log'))

    def test_column_formula_is_passed_unchanged_to_native_engine(self):
        # This is transport coverage, not a replacement parser or semantic assertion.
        for formula in ('intensity','(intensity > 0) & (uncertainty < 30)'):
            with self.subTest(formula=formula),TemporaryDirectory() as directory:
                root=Path(directory)
                _,pipeline,bridge,source,config=self.fixture(root)
                config['pre_drift_postfit']={'formula':formula}
                def child(command,**kwargs):
                    settings=root/'pre-drift-settings.txt'
                    self.assertIn('action=filter formula=['+formula+']',settings.read_text(encoding='utf-8'))
                    (root/'pre-drift.csv').write_text('native output')
                    settings.with_suffix('.txt.done').write_text('complete')
                    return SimpleNamespace(returncode=0)
                with patch.object(table_stages,'import_module',return_value=bridge), \
                        patch.object(table_stages.subprocess,'run',side_effect=child):
                    result,metadata=table_stages.run(pipeline,'pre_drift_postfit',source,config,root)
                self.assertEqual(metadata['operations'],['action=filter formula=['+formula+']'])
                self.assertEqual(Path(result['path']).name,'pre-drift.csv')


if __name__=='__main__':
    unittest.main()
