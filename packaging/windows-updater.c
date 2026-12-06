#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <wchar.h>

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, PWSTR arguments, int show)
{
    (void)instance; (void)previous; (void)arguments; (void)show;
    wchar_t folder[16000], python[16100], command[32400];
    DWORD length = GetModuleFileNameW(NULL, folder, ARRAYSIZE(folder));
    if (!length || length >= ARRAYSIZE(folder))
        return 1;
    wchar_t *separator = wcsrchr(folder, L'\\');
    if (!separator)
        return 1;
    *separator = L'\0';
    if (swprintf(python, ARRAYSIZE(python), L"%ls\\runtime\\pythonw.exe", folder) < 0 ||
        swprintf(command, ARRAYSIZE(command), L"\"%ls\" \"%ls\\updater.pyc\"", python, folder) < 0)
        return 1;
    STARTUPINFOW startup = {0};
    PROCESS_INFORMATION child = {0};
    startup.cb = sizeof(startup);
    if (!CreateProcessW(python, command, NULL, NULL, FALSE, 0, NULL, folder, &startup, &child)) {
        MessageBoxW(NULL, L"Extract all updater files before starting Update.exe.", L"OpenRoom Update", MB_OK | MB_ICONERROR);
        return 1;
    }
    CloseHandle(child.hThread);
    WaitForSingleObject(child.hProcess, INFINITE);
    CloseHandle(child.hProcess);
    return 0;
}
