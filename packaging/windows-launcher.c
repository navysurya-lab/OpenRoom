#define UNICODE
#define _UNICODE
#include <windows.h>
#include <wchar.h>
#include <stdio.h>

int wmain(void)
{
    wchar_t folder[16000];
    wchar_t runtime[16100];
    wchar_t command[32400];
    DWORD length = GetModuleFileNameW(NULL, folder, ARRAYSIZE(folder));
    if (!length || length == ARRAYSIZE(folder))
        return 1;

    wchar_t *separator = wcsrchr(folder, L'\\');
    if (!separator)
        return 1;
    *separator = L'\0';

    int result = swprintf(runtime, ARRAYSIZE(runtime), L"%ls\\runtime\\python.exe", folder);
    if (result < 0 || (size_t)result >= ARRAYSIZE(runtime))
        return 1;
    result = swprintf(command, ARRAYSIZE(command), L"\"%ls\" \"%ls\\launch.pyc\"", runtime, folder);
    if (result < 0 || (size_t)result >= ARRAYSIZE(command))
        return 1;

    STARTUPINFOW startup = {0};
    PROCESS_INFORMATION process = {0};
    startup.cb = sizeof(startup);
    if (!CreateProcessW(runtime, command, NULL, NULL, FALSE, 0, NULL, folder, &startup, &process)) {
        fwprintf(stderr, L"OpenRoom could not start the bundled Python runtime (Windows error %lu).\n", GetLastError());
        return 1;
    }
    CloseHandle(process.hThread);
    DWORD code = 1;
    if (WaitForSingleObject(process.hProcess, INFINITE) == WAIT_OBJECT_0)
        GetExitCodeProcess(process.hProcess, &code);
    CloseHandle(process.hProcess);
    return (int)code;
}
