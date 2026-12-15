"""Resource policy preserves JVM properties and prevents conflicting heap limits."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'gui'))
import java_memory


class JavaMemory(unittest.TestCase):
    def test_physical_memory_percentage_is_used_instead_of_fixed_ten_gib(self):
        for physical_gib, expected_mib in ((16, 8192), (64, 32768)):
            with self.subTest(physical_gib=physical_gib):
                plan = java_memory.resolve(50, physical_gib * 1024 ** 3)
                self.assertEqual(plan['max_heap_mib'], expected_mib)
                self.assertEqual(plan['jvm_option'], f'-Xmx{expected_mib}m')
                self.assertEqual(plan['percent'], 50)

    def test_default_uses_detected_total_ram(self):
        with patch.object(java_memory, 'physical_memory_bytes', return_value=32 * 1024 ** 3):
            self.assertEqual(java_memory.resolve()['max_heap_mib'], 16384)

    def test_invalid_percentages_fail_before_launch(self):
        for value in (None, '', 'abc', False, True, float('nan'), float('inf'), 9.9, 75.1):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, '10 to 75'):
                java_memory.resolve(value, 16 * 1024 ** 3)
        self.assertEqual(java_memory.validate_percent('10'), 10)
        self.assertEqual(java_memory.validate_percent('75'), 75)

    def test_invalid_memory_cannot_create_a_guessed_heap(self):
        for value in (0, -1, False, 2.5):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'positive byte count'):
                java_memory.resolve(50, value)
        with patch.object(java_memory, 'physical_memory_bytes', side_effect=RuntimeError('cannot detect')):
            with self.assertRaisesRegex(RuntimeError, 'cannot detect'):
                java_memory.resolve()

    def test_child_heap_replaces_conflicts_without_losing_other_options(self):
        original = {
            'JAVA_TOOL_OPTIONS': '-Dsample="hello world" -Xmx10g -Xms8g -Dpath="C:\\Data Folder\\x"',
            '_JAVA_OPTIONS': '-XX:MaxHeapSize=2g -XX:InitialHeapSize=1g -Dother=yes',
            'JDK_JAVA_OPTIONS': '-XX:MaxRAMPercentage=90 -XX:InitialRAMPercentage=20 -ea',
            'OTHER_SETTING': 'unchanged',
        }
        snapshot = original.copy()
        plan = java_memory.resolve(50, 8 * 1024 ** 3)
        child = java_memory.apply(original, plan)
        self.assertEqual(original, snapshot)
        self.assertEqual(child['JAVA_TOOL_OPTIONS'],
                         '-Dsample="hello world" -Dpath="C:\\Data Folder\\x" -Xmx4096m')
        self.assertEqual(child['_JAVA_OPTIONS'], '-Dother=yes')
        self.assertEqual(child['JDK_JAVA_OPTIONS'], '-ea')
        self.assertEqual(child['OTHER_SETTING'], 'unchanged')

    def test_quoted_and_alternative_heap_options_cannot_override_policy(self):
        original = {'JAVA_TOOL_OPTIONS': '"-Xmx12g" -XX:SoftMaxHeapSize=1g -XX:MaxRAM=9g -XX:MaxRAMFraction=1',
                    '_JAVA_OPTIONS': "'-Xms2g' -XX:MinRAMPercentage=99 -XX:InitialRAMFraction=1"}
        child = java_memory.apply(original, plan=java_memory.resolve(50, 16 * 1024 ** 3))
        self.assertEqual(child['JAVA_TOOL_OPTIONS'], '-Xmx8192m')
        self.assertNotIn('_JAVA_OPTIONS', child)

    def test_actual_platform_memory_can_be_detected(self):
        self.assertGreater(java_memory.physical_memory_bytes(), 0)

    @unittest.skipIf(os.name == 'nt', 'POSIX API test')
    def test_posix_detection_uses_page_size_times_pages(self):
        with patch.object(java_memory.os, 'sysconf', side_effect=[1024, 4096]):
            self.assertEqual(java_memory.physical_memory_bytes(), 4194304)


if __name__ == '__main__':
    unittest.main()
