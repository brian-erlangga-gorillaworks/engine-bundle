@echo off
if not "%~5"=="%UI_CHECK_EXPECTED_TARGET%" exit /b 1
echo run>>"%UI_CHECK_FAKE_COUNT%"
type "%UI_CHECK_FAKE_DETECTOR%"
if defined UI_CHECK_FAKE_EXIT exit /b %UI_CHECK_FAKE_EXIT%
exit /b 2
