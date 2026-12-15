/* Windows-only smoke test. Run in an isolated fixture prepared by tools/verify.py.
 * The child has a unique package SID, no capabilities and read-only fixture access.
 */
#define _WIN32_WINNT 0x0A00
#include <windows.h>
#include <userenv.h>
#include <aclapi.h>
#include <stdio.h>
#include <wchar.h>

static DWORD allow_fixture_read(wchar_t *root, PSID sid)
{
    PACL original = NULL, combined = NULL;
    PSECURITY_DESCRIPTOR descriptor = NULL;
    EXPLICIT_ACCESSW access = {0};
    DWORD rc = GetNamedSecurityInfoW(root, SE_FILE_OBJECT, DACL_SECURITY_INFORMATION,
                                     NULL, NULL, &original, NULL, &descriptor);
    if (rc != ERROR_SUCCESS)
        return rc;
    access.grfAccessPermissions = FILE_GENERIC_READ | FILE_GENERIC_EXECUTE;
    access.grfAccessMode = GRANT_ACCESS;
    access.grfInheritance = SUB_CONTAINERS_AND_OBJECTS_INHERIT;
    BuildTrusteeWithSidW(&access.Trustee, sid);
    rc = SetEntriesInAclW(1, &access, original, &combined);
    if (rc == ERROR_SUCCESS)
        rc = SetNamedSecurityInfoW(root, SE_FILE_OBJECT, DACL_SECURITY_INFORMATION,
                                    NULL, NULL, combined, NULL);
    LocalFree(descriptor);
    LocalFree(combined);
    return rc;
}

static BOOL check_child(PSID sid, const wchar_t *program, wchar_t *args)
{
    STARTUPINFOEXW start = {0};
    SECURITY_CAPABILITIES capabilities = {0};
    PROCESS_INFORMATION child = {0};
    HANDLE token = NULL;
    SECURITY_ATTRIBUTES sa = { sizeof(sa), NULL, TRUE };
    HANDLE io[2] = { INVALID_HANDLE_VALUE, INVALID_HANDLE_VALUE };
    SIZE_T bytes = 0;
    DWORD length = 0, confined = 0, code = 1;
    BOOL success = FALSE;
    const wchar_t *stage = L"attributes";
    wchar_t image[MAX_PATH], work[MAX_PATH];
    DWORD n = GetFullPathNameW(program, MAX_PATH, image, NULL);
    if (!n || n >= MAX_PATH)
        return FALSE;
    n = GetFullPathNameW(L"repo", MAX_PATH, work, NULL);
    if (!n || n >= MAX_PATH)
        return FALSE;
    start.StartupInfo.cb = sizeof(start);
    capabilities.AppContainerSid = sid;
    InitializeProcThreadAttributeList(NULL, 2, 0, &bytes);
    start.lpAttributeList = LocalAlloc(LPTR, bytes);
    if (!start.lpAttributeList)
        return FALSE;
    if (!InitializeProcThreadAttributeList(start.lpAttributeList, 2, 0, &bytes)) {
        LocalFree(start.lpAttributeList);
        return FALSE;
    }
    /* Inherit only these fixture handles, never the CI runner's standard handles. */
    io[0] = CreateFileW(L"empty.gitconfig", GENERIC_READ, FILE_SHARE_READ, &sa,
                        OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    io[1] = CreateFileW(L"child.log", FILE_APPEND_DATA, FILE_SHARE_READ | FILE_SHARE_WRITE,
                        &sa, OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (io[0] == INVALID_HANDLE_VALUE || io[1] == INVALID_HANDLE_VALUE)
        goto done;
    start.StartupInfo.dwFlags |= STARTF_USESTDHANDLES;
    start.StartupInfo.hStdInput = io[0];
    start.StartupInfo.hStdOutput = io[1];
    start.StartupInfo.hStdError = io[1];
    if (!UpdateProcThreadAttribute(start.lpAttributeList, 0,
                                   PROC_THREAD_ATTRIBUTE_HANDLE_LIST, io, sizeof(io), NULL, NULL))
        goto done;
    if (!UpdateProcThreadAttribute(start.lpAttributeList, 0,
                                   PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES,
                                   &capabilities, sizeof(capabilities), NULL, NULL))
        goto done;
    stage = L"start";
    if (!CreateProcessW(image, args, NULL, NULL, TRUE,
                        CREATE_SUSPENDED | CREATE_NO_WINDOW | EXTENDED_STARTUPINFO_PRESENT,
                        NULL, work, &start.StartupInfo, &child))
        goto done;
    stage = L"token";
    if (!OpenProcessToken(child.hProcess, TOKEN_QUERY, &token) ||
        !GetTokenInformation(token, TokenIsAppContainer, &confined, sizeof(confined), &length) ||
        !confined || ResumeThread(child.hThread) == (DWORD)-1)
        goto done;
    stage = L"exit";
    if (WaitForSingleObject(child.hProcess, 30000) == WAIT_OBJECT_0 &&
        GetExitCodeProcess(child.hProcess, &code) && code == 0)
        success = TRUE;
done:
    if (!success) {
        fwprintf(stderr, L"AppContainer test failed for %ls at %ls (exit=0x%lx, error=%lu)\n",
                 program, stage, code, GetLastError());
        if (child.hProcess && WaitForSingleObject(child.hProcess, 0) == WAIT_TIMEOUT) {
            TerminateProcess(child.hProcess, 1);
            WaitForSingleObject(child.hProcess, 5000);
        }
    }
    for (int i = 0; i < 2; ++i)
        if (io[i] != INVALID_HANDLE_VALUE) CloseHandle(io[i]);
    if (token) CloseHandle(token);
    if (child.hThread) CloseHandle(child.hThread);
    if (child.hProcess) CloseHandle(child.hProcess);
    DeleteProcThreadAttributeList(start.lpAttributeList);
    LocalFree(start.lpAttributeList);
    return success;
}

int wmain(void)
{
    wchar_t name[64], root[32768];
    wchar_t git[] = L"git.exe diff --quiet HEAD --";
    wchar_t msys[] = L"msys-pipe.exe";
    DWORD length = GetCurrentDirectoryW(32768, root);
    PSID sid = NULL;
    HRESULT hr;
    int failed = 1;
    if (!length || length >= 32768 ||
        GetFileAttributesW(L"repo\\.git\\HEAD") == INVALID_FILE_ATTRIBUTES ||
        GetFileAttributesW(L"runtime\\mingw64\\bin\\git.exe") == INVALID_FILE_ATTRIBUTES ||
        GetFileAttributesW(L"runtime\\usr\\bin\\msys-pipe.exe") == INVALID_FILE_ATTRIBUTES)
        return 1;
    swprintf(name, 64, L"GitSmoke.%lu.%llu", GetCurrentProcessId(), GetTickCount64());
    hr = CreateAppContainerProfile(name, name, L"Temporary Git smoke test", NULL, 0, &sid);
    if (FAILED(hr)) {
        fwprintf(stderr, L"Cannot create temporary AppContainer (0x%lx)\n", (DWORD)hr);
        return 1;
    }
    DWORD rc = allow_fixture_read(root, sid);
    if (rc != ERROR_SUCCESS)
        fwprintf(stderr, L"Cannot grant fixture access (%lu)\n", rc);
    else {
        BOOL git_ok = check_child(sid, L"runtime\\mingw64\\bin\\git.exe", git);
        BOOL msys_ok = check_child(sid, L"runtime\\usr\\bin\\msys-pipe.exe", msys);
        failed = !git_ok || !msys_ok;
    }
    FreeSid(sid);
    for (int i = 0; i < 10; ++i) {
        hr = DeleteAppContainerProfile(name);
        if (SUCCEEDED(hr))
            break;
        Sleep(150);
    }
    if (FAILED(hr)) {
        fwprintf(stderr, L"Cannot delete temporary profile %ls (0x%lx)\n", name, (DWORD)hr);
        return 1;
    }
    return failed;
}
