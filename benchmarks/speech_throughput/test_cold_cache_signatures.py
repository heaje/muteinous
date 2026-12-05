from __future__ import annotations

import ctypes
import unittest
from unittest.mock import patch

import cold_cache


class ColdCacheSignatureTests(unittest.TestCase):
    def test_declare_sets_argtypes_and_restype_on_assignable_callable(self) -> None:
        class FakeFunction:
            def __call__(self, *_args: object) -> int:
                return 1

        function = FakeFunction()
        arguments = [ctypes.c_void_p, ctypes.c_uint32]

        cold_cache._declare(function, arguments, ctypes.c_int)

        self.assertEqual(function.argtypes, arguments)
        self.assertIs(function.restype, ctypes.c_int)

    def test_unheld_privilege_reports_clear_error_with_bound_method_fakes(self) -> None:
        class FakeAdvapi:
            def OpenProcessToken(
                self, _process: object, _access: int, token_pointer: object
            ) -> bool:
                token_pointer._obj.value = 1
                return True

            def LookupPrivilegeValueW(
                self, _system: object, _name: str, luid_pointer: object
            ) -> bool:
                luid_pointer._obj.LowPart = 2
                luid_pointer._obj.HighPart = 0
                return True

            def AdjustTokenPrivileges(self, *_args: object) -> bool:
                return False

        class FakeKernel:
            def GetCurrentProcess(self) -> int:
                return 1

            def CloseHandle(self, _handle: object) -> bool:
                return True

        with (
            patch("cold_cache.ctypes.set_last_error", create=True),
            patch("cold_cache.ctypes.get_last_error", return_value=1300, create=True),
            self.assertRaisesRegex(
                RuntimeError, "privilege not held \\(run elevated\\)"
            ),
        ):
            cold_cache.enable_profile_privilege(FakeAdvapi(), FakeKernel())

    def test_token_privileges_has_expected_single_privilege_layout(self) -> None:
        self.assertEqual(ctypes.sizeof(cold_cache._LUID), 8)
        self.assertEqual(ctypes.sizeof(cold_cache._LUID_AND_ATTRIBUTES), 12)
        self.assertEqual(ctypes.sizeof(cold_cache._TOKEN_PRIVILEGES), 16)


if __name__ == "__main__":
    unittest.main()
