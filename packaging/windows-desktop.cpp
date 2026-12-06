#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <windows.h>
#include <winhttp.h>
#include <shlobj.h>
#include <objbase.h>
#include <WebView2.h>
#include <string>
#include <utility>

static constexpr auto JobName = L"Local\\OpenRoom.Desktop.Job.v1";
static constexpr auto StopName = L"Local\\OpenRoom.Desktop.Stop.v1";
static constexpr auto WindowClass = L"OpenRoomDesktopWindow";

#ifdef OPENROOM_STOP
int WINAPI wWinMain(HINSTANCE, HINSTANCE, PWSTR, int) {
    HANDLE stop = OpenEventW(EVENT_MODIFY_STATE, FALSE, StopName);
    HANDLE job = OpenJobObjectW(JOB_OBJECT_QUERY | JOB_OBJECT_TERMINATE, FALSE, JobName);
    if (stop) {
        SetEvent(stop);
        CloseHandle(stop);
    }
    if (job) {
        for (int tick = 0; tick < 45; ++tick) {
            JOBOBJECT_BASIC_ACCOUNTING_INFORMATION stats{};
            if (!QueryInformationJobObject(job, JobObjectBasicAccountingInformation, &stats, sizeof(stats), nullptr)
                    || stats.ActiveProcesses == 0) {
                CloseHandle(job);
                return 0;
            }
            Sleep(100);
        }
        const bool stopped = TerminateJobObject(job, 1);
        CloseHandle(job);
        return stopped ? 0 : 1;
    }
    return 0;
}
#else

static HWND window;
static ICoreWebView2Controller *controller;
static ICoreWebView2 *view;
static bool initializing;
static bool startup_failed;
static unsigned attempts;
static INTERNET_PORT port;
static std::wstring root_url, user_data;

template<class Interface> constexpr GUID callback_id() {
    if constexpr (__is_same(Interface, ICoreWebView2CreateCoreWebView2EnvironmentCompletedHandler))
        return {0x4e8a3389, 0xc9d8, 0x4bd2, {0xb6, 0xb5, 0x12, 0x4f, 0xee, 0x6c, 0xc1, 0x4d}};
    else if constexpr (__is_same(Interface, ICoreWebView2CreateCoreWebView2ControllerCompletedHandler))
        return {0x6c4819f3, 0xc9b7, 0x4260, {0x81, 0x27, 0xc9, 0xf5, 0xbd, 0xe7, 0xf6, 0x8c}};
    else
        return {0x9adbe429, 0xf36d, 0x432b, {0x9d, 0xdc, 0xf8, 0x88, 0x1f, 0xbd, 0x76, 0xe3}};
}

template<class Interface, class Fn> class Callback final : public Interface {
    Fn handler;
    LONG count = 1;
public:
    explicit Callback(Fn callback) : handler(std::move(callback)) {}
    HRESULT STDMETHODCALLTYPE QueryInterface(REFIID id, void **result) override {
        if (!result) return E_POINTER;
        if (id == IID_IUnknown || id == callback_id<Interface>()) {
            *result = static_cast<Interface*>(this);
            AddRef();
            return S_OK;
        }
        *result = nullptr;
        return E_NOINTERFACE;
    }
    ULONG STDMETHODCALLTYPE AddRef() override { return InterlockedIncrement(&count); }
    ULONG STDMETHODCALLTYPE Release() override {
        const auto remaining = InterlockedDecrement(&count);
        if (!remaining) delete this;
        return remaining;
    }
    // The completion and navigation interfaces have different Invoke signatures.
    HRESULT STDMETHODCALLTYPE Invoke(HRESULT error, ICoreWebView2Environment *environment) {
        if constexpr (__is_same(Interface, ICoreWebView2CreateCoreWebView2EnvironmentCompletedHandler))
            return handler(error, environment);
        return E_NOTIMPL;
    }
    HRESULT STDMETHODCALLTYPE Invoke(HRESULT error, ICoreWebView2Controller *value) {
        if constexpr (__is_same(Interface, ICoreWebView2CreateCoreWebView2ControllerCompletedHandler))
            return handler(error, value);
        return E_NOTIMPL;
    }
    HRESULT STDMETHODCALLTYPE Invoke(ICoreWebView2 *sender, ICoreWebView2NavigationStartingEventArgs *args) {
        if constexpr (__is_same(Interface, ICoreWebView2NavigationStartingEventHandler))
            return handler(sender, args);
        return E_NOTIMPL;
    }
};

template<class Interface, class Fn> auto callback(Fn fn) {
    return new Callback<Interface, Fn>(std::move(fn));
}

static void show_error(const wchar_t *text) {
    if (startup_failed) return;
    startup_failed = true;
    MessageBoxW(window, text, L"OpenRoom", MB_OK | MB_ICONERROR);
    PostQuitMessage(1);
}

static bool probe_core() {
    HINTERNET http = WinHttpOpen(L"OpenRoom", WINHTTP_ACCESS_TYPE_NO_PROXY, nullptr, nullptr, 0);
    if (!http) return false;
    WinHttpSetTimeouts(http, 300, 300, 300, 300);
    HINTERNET connection = WinHttpConnect(http, L"127.0.0.1", port, 0);
    HINTERNET request = connection ? WinHttpOpenRequest(connection, L"GET", L"/api/zones",
                                                       nullptr, nullptr, nullptr, 0) : nullptr;
    DWORD status = 0, length = sizeof(status);
    bool ready = request && WinHttpSendRequest(request, nullptr, 0, nullptr, 0, 0, 0)
        && WinHttpReceiveResponse(request, nullptr)
        && WinHttpQueryHeaders(request, WINHTTP_QUERY_STATUS_CODE | WINHTTP_QUERY_FLAG_NUMBER,
                               nullptr, &status, &length, nullptr) && status == 200;
    if (request) WinHttpCloseHandle(request);
    if (connection) WinHttpCloseHandle(connection);
    WinHttpCloseHandle(http);
    return ready;
}

static void start_webview() {
    HMODULE loader = LoadLibraryW(L"WebView2Loader.dll");
    using Create = HRESULT (STDAPICALLTYPE *)(PCWSTR, PCWSTR, ICoreWebView2EnvironmentOptions *,
        ICoreWebView2CreateCoreWebView2EnvironmentCompletedHandler *);
    auto create = loader ? reinterpret_cast<Create>(GetProcAddress(loader,
                       "CreateCoreWebView2EnvironmentWithOptions")) : nullptr;
    if (!create) {
        show_error(L"WebView2Loader.dll is missing. Extract the entire OpenRoom ZIP.");
        return;
    }
    auto environment_callback = callback<ICoreWebView2CreateCoreWebView2EnvironmentCompletedHandler>(
        [](HRESULT result, ICoreWebView2Environment *environment) -> HRESULT {
            if (FAILED(result) || !environment) {
                show_error(L"WebView2 could not start. Install the Microsoft Edge WebView2 Evergreen Runtime.");
                return S_OK;
            }
            auto controller_callback = callback<ICoreWebView2CreateCoreWebView2ControllerCompletedHandler>(
                [](HRESULT result, ICoreWebView2Controller *created) -> HRESULT {
                    if (FAILED(result) || !created || FAILED(created->get_CoreWebView2(&view))) {
                        show_error(L"The OpenRoom WebView could not start.");
                        return S_OK;
                    }
                    controller = created;
                    controller->AddRef();
                    auto nav = callback<ICoreWebView2NavigationStartingEventHandler>(
                        [](ICoreWebView2 *, ICoreWebView2NavigationStartingEventArgs *args) -> HRESULT {
                            PWSTR uri = nullptr;
                            if (SUCCEEDED(args->get_Uri(&uri)) && uri) {
                                if (std::wstring(uri).rfind(root_url, 0) != 0)
                                    args->put_Cancel(TRUE);
                                CoTaskMemFree(uri);
                            }
                            return S_OK;
                        });
                    EventRegistrationToken token{};
                    view->add_NavigationStarting(nav, &token);
                    nav->Release();
                    RECT bounds{};
                    GetClientRect(window, &bounds);
                    controller->put_Bounds(bounds);
                    if (FAILED(view->Navigate(root_url.c_str())))
                        show_error(L"The OpenRoom address could not be loaded.");
                    return S_OK;
                });
            HRESULT status = environment->CreateCoreWebView2Controller(window, controller_callback);
            controller_callback->Release();
            if (FAILED(status)) show_error(L"WebView2 could not create the OpenRoom window.");
            return S_OK;
        });
    const HRESULT status = create(nullptr, user_data.c_str(), nullptr, environment_callback);
    environment_callback->Release();
    if (FAILED(status)) show_error(L"WebView2 could not start. Install the Microsoft Edge WebView2 Evergreen Runtime.");
}

static LRESULT CALLBACK window_message(HWND hwnd, UINT msg, WPARAM wparam, LPARAM lparam) {
    switch (msg) {
        case WM_DESTROY: PostQuitMessage(0); return 0;
        case WM_SIZE:
            if (controller) {
                RECT bounds{};
                GetClientRect(hwnd, &bounds);
                controller->put_Bounds(bounds);
            }
            return 0;
        case WM_TIMER:
            if (initializing) return 0;
            if (probe_core()) {
                initializing = true;
                KillTimer(hwnd, 1);
                start_webview();
            } else if (++attempts > 120) {
                show_error(L"OpenRoom did not start. See desktop.log and mpd.log in %LOCALAPPDATA%\\OpenRoom.");
            }
            return 0;
        default: return DefWindowProcW(hwnd, msg, wparam, lparam);
    }
}

static std::wstring environment_value(const wchar_t *name) {
    const DWORD length = GetEnvironmentVariableW(name, nullptr, 0);
    if (!length) return {};
    std::wstring result(length, L'\0');
    const DWORD used = GetEnvironmentVariableW(name, result.data(), length);
    if (!used || used >= length) return {};
    result.resize(used);
    return result;
}

static bool pick_music_folder() {
    BROWSEINFOW info{};
    info.lpszTitle = L"Choose the folder that contains your music";
    info.ulFlags = BIF_RETURNONLYFSDIRS | BIF_NEWDIALOGSTYLE;
    PIDLIST_ABSOLUTE selected = SHBrowseForFolderW(&info);
    if (!selected) return false;
    wchar_t path[MAX_PATH];
    const bool success = SHGetPathFromIDListW(selected, path)
        && SetEnvironmentVariableW(L"OPENROOM_DESKTOP_MUSIC", path);
    CoTaskMemFree(selected);
    return success;
}

static INTERNET_PORT choose_port(INTERNET_PORT requested) {
    WSADATA data{};
    if (WSAStartup(MAKEWORD(2, 2), &data)) return 0;
    SOCKET probe = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    sockaddr_in endpoint{};
    endpoint.sin_family = AF_INET;
    endpoint.sin_port = htons(requested);
    endpoint.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    int length = sizeof(endpoint);
    INTERNET_PORT selected = 0;
    if (probe != INVALID_SOCKET) {
        if (bind(probe, reinterpret_cast<sockaddr*>(&endpoint), length) == 0 &&
            getsockname(probe, reinterpret_cast<sockaddr*>(&endpoint), &length) == 0)
            selected = ntohs(endpoint.sin_port);
        closesocket(probe);
    }
    WSACleanup();
    return selected;
}

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE, PWSTR arguments, int show) {
    const HRESULT init = CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED);
    if (FAILED(init)) return 1;
    HANDLE job = CreateJobObjectW(nullptr, JobName);
    if (!job || GetLastError() == ERROR_ALREADY_EXISTS) {
        MessageBoxW(nullptr, L"OpenRoom is already running or could not create its process group.",
                    L"OpenRoom", MB_OK | MB_ICONINFORMATION);
        if (job) CloseHandle(job);
        CoUninitialize();
        return 1;
    }
    HANDLE stop = CreateEventW(nullptr, TRUE, FALSE, StopName);
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION limit{};
    limit.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | JOB_OBJECT_LIMIT_BREAKAWAY_OK;
    wchar_t module[32768];
    DWORD size = GetModuleFileNameW(nullptr, module, ARRAYSIZE(module));
    std::wstring folder;
    if (size && size < ARRAYSIZE(module)) {
        folder.assign(module, size);
        folder.resize(folder.find_last_of(L"\\"));
    }
    const auto data_root = environment_value(L"LOCALAPPDATA");
    const auto data_folder = data_root + L"\\OpenRoom";
    auto config_folder = environment_value(L"OPENROOM_CONFIG_DIR");
    if (config_folder.empty()) config_folder = data_folder + L"\\config";
    const auto settings = config_folder + L"\\desktop-config.yml";
    const auto zones_settings = config_folder + L"\\zones-config.yml";
    const auto legacy_settings = data_folder + L"\\desktop.json";
    bool choose = std::wstring(arguments).find(L"--choose-music") != std::wstring::npos;
    user_data = data_folder + L"\\WebView2";
    HANDLE process = nullptr;
    int exit_code = 1;
    if (stop && !folder.empty() && !data_root.empty()
        && SetInformationJobObject(job, JobObjectExtendedLimitInformation, &limit, sizeof(limit))) {
        const bool needs_folder = choose || (environment_value(L"OPENROOM_ZONES").empty()
                                   && GetFileAttributesW(settings.c_str()) == INVALID_FILE_ATTRIBUTES
                                   && GetFileAttributesW(legacy_settings.c_str()) == INVALID_FILE_ATTRIBUTES
                                   && GetFileAttributesW(zones_settings.c_str()) == INVALID_FILE_ATTRIBUTES);
        if (needs_folder && !pick_music_folder()) goto done;
        const auto configured_port = environment_value(L"OPENROOM_PORT");
        auto desired_port = configured_port.empty() ? 8765UL : wcstoul(configured_port.c_str(), nullptr, 10);
        if (!desired_port || desired_port > 65535 || !(port = choose_port(static_cast<INTERNET_PORT>(desired_port)))) {
            show_error(L"The OpenRoom port is already in use or invalid. Close the other OpenRoom instance first.");
            goto done;
        }
        root_url = L"http://127.0.0.1:" + std::to_wstring(port) + L"/";
        const auto python = folder + L"\\runtime\\python.exe";
        std::wstring command = L"\"" + python + L"\" \"" + folder + L"\\windows-desktop.pyc\"";
        STARTUPINFOW startup{};
        startup.cb = sizeof(startup);
        PROCESS_INFORMATION child{};
        if (!CreateProcessW(python.c_str(), command.data(), nullptr, nullptr, FALSE,
                            CREATE_SUSPENDED | CREATE_NO_WINDOW, nullptr, folder.c_str(), &startup, &child)) {
            show_error(L"The bundled OpenRoom runtime could not be started.");
            goto done;
        }
        process = child.hProcess;
        if (!AssignProcessToJobObject(job, process) || ResumeThread(child.hThread) == DWORD(-1)) {
            TerminateProcess(process, 1);
            CloseHandle(child.hThread);
            show_error(L"Windows could not supervise the OpenRoom runtime.");
            goto done;
        }
        CloseHandle(child.hThread);
        WNDCLASSW klass{};
        klass.hInstance = instance;
        klass.lpfnWndProc = window_message;
        klass.lpszClassName = WindowClass;
        klass.hCursor = LoadCursorW(nullptr, IDC_ARROW);
        klass.hbrBackground = reinterpret_cast<HBRUSH>(COLOR_WINDOW + 1);
        RegisterClassW(&klass);
        window = CreateWindowExW(0, WindowClass, L"OpenRoom", WS_OVERLAPPEDWINDOW,
                                 CW_USEDEFAULT, CW_USEDEFAULT, 1220, 820, nullptr, nullptr, instance, nullptr);
        if (!window) goto done;
        ShowWindow(window, show);
        SetTimer(window, 1, 200, nullptr);
        HANDLE handles[] = {stop, process};
        for (;;) {
            const DWORD signal = MsgWaitForMultipleObjects(2, handles, FALSE, INFINITE, QS_ALLINPUT);
            if (signal == WAIT_OBJECT_0) { exit_code = 0; break; }
            if (signal == WAIT_OBJECT_0 + 1) {
                show_error(L"OpenRoom stopped. See desktop.log and mpd.log in %LOCALAPPDATA%\\OpenRoom.");
                break;
            }
            if (signal != WAIT_OBJECT_0 + 2) break;
            MSG event{};
            while (PeekMessageW(&event, nullptr, 0, 0, PM_REMOVE)) {
                if (event.message == WM_QUIT) { exit_code = static_cast<int>(event.wParam); goto done; }
                TranslateMessage(&event);
                DispatchMessageW(&event);
            }
        }
    }
done:
    if (view) view->Release();
    if (controller) { controller->Close(); controller->Release(); }
    if (window && IsWindow(window)) DestroyWindow(window);
    if (process) {
        if (stop) SetEvent(stop);
        if (WaitForSingleObject(process, 3500) != WAIT_OBJECT_0)
            TerminateJobObject(job, 0);
        CloseHandle(process);
    }
    if (stop) CloseHandle(stop);
    CloseHandle(job);
    CoUninitialize();
    return exit_code;
}
#endif
