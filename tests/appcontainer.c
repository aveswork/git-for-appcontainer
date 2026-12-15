/* Windows-only smoke test. Run in an isolated fixture prepared by tools/verify.py.
 * The child has a unique package SID, no capabilities and read-only fixture access.
 */
#define _WIN32_WINNT 0x0A00
#include <windows.h>
#include <userenv.h>
#include <aclapi.h>
#include <stdio.h>
#include <string.h>
#include <wchar.h>

/* Elevated Windows runners can create directories owned by Administrators.
 * AppContainer tokens do not carry an enabled Administrators SID. Make the
 * runner account the owner of only the new disposable worktree and .git.
 * This keeps Git's repository ownership check in effect. */
static DWORD own_test_directory(wchar_t *path, PSID user)
{
    PSID owner = NULL;
    PSECURITY_DESCRIPTOR descriptor = NULL;
    DWORD attributes = GetFileAttributesW(path);
    if (attributes == INVALID_FILE_ATTRIBUTES || !(attributes & FILE_ATTRIBUTE_DIRECTORY) ||
        (attributes & FILE_ATTRIBUTE_REPARSE_POINT))
        return ERROR_INVALID_DATA;
    DWORD rc = GetNamedSecurityInfoW(path, SE_FILE_OBJECT, OWNER_SECURITY_INFORMATION,
                                     &owner, NULL, NULL, NULL, &descriptor);
    if (rc == ERROR_SUCCESS && (!owner || !IsValidSid(owner)))
        rc = ERROR_INVALID_OWNER;
    if (rc == ERROR_SUCCESS && !EqualSid(owner, user)) {
        if (!IsWellKnownSid(owner, WinBuiltinAdministratorsSid)) {
            rc = ERROR_INVALID_OWNER;
        } else {
            rc = SetNamedSecurityInfoW(path, SE_FILE_OBJECT, OWNER_SECURITY_INFORMATION,
                                       user, NULL, NULL, NULL);
            if (rc == ERROR_SUCCESS)
                fwprintf(stderr, L"Assigned test directory %ls to the runner account\n", path);
        }
    }
    LocalFree(descriptor);
    return rc;
}

static DWORD allow_fixture_read(wchar_t *root, PSID sid);

static DWORD prepare_test_access(wchar_t *root)
{
    HANDLE token = NULL;
    union {
        TOKEN_USER token_user;
        BYTE storage[sizeof(TOKEN_USER) + SECURITY_MAX_SID_SIZE];
    } account;
    DWORD length, rc;
    if (!OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &token))
        return GetLastError();
    if (!GetTokenInformation(token, TokenUser, &account, sizeof(account), &length))
        rc = GetLastError();
    else {
        rc = own_test_directory(L"repo", account.token_user.User.Sid);
        if (rc == ERROR_SUCCESS)
            rc = own_test_directory(L"repo\\.git", account.token_user.User.Sid);
        /* A runner can inherit access through Administrators only. Grant read
           and execute on this temporary tree to the actual account as well as
           to the package SID. Neither grant conveys write access. */
        if (rc == ERROR_SUCCESS)
            rc = allow_fixture_read(root, account.token_user.User.Sid);
    }
    CloseHandle(token);
    return rc;
}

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
    HANDLE token = NULL, reader = NULL;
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
    /* Bash can fail during startup with a regular file as inherited output
       in an AppContainer. Give it a pipe and keep the read end in the parent. */
    if (io[0] == INVALID_HANDLE_VALUE ||
        !CreatePipe(&reader, &io[1], &sa, 4096) ||
        !SetHandleInformation(reader, HANDLE_FLAG_INHERIT, 0))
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
    if (reader) {
        /* The commands are quiet on success. Keep the first diagnostic line
           bounded even if a process emits excessive output or times out. */
        DWORD available, count;
        char msg[512];
        if (!success && PeekNamedPipe(reader, NULL, 0, NULL, &available, NULL) && available &&
            ReadFile(reader, msg, min(available, sizeof(msg) - 1), &count, NULL)) {
            msg[count] = 0;
            msg[strcspn(msg, "\r\n")] = 0;
            fwprintf(stderr, L"Child diagnostic: %hs\n", msg);
        }
        CloseHandle(reader);
    }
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
    wchar_t status[] = L"git.exe status --porcelain=v1 --untracked-files=no";
    wchar_t bash[] = L"bash.exe --noprofile --norc -ec \""
                     L"printf 'pass\\n' | { read -r line && [[ $line = pass ]]; }\"";
    wchar_t shell[] = L"sh.exe --noprofile --norc -ec \"set -o pipefail; "
                      L"git ls-files --error-unmatch -- 'nested folder/file.txt' | "
                      L"{ read -r line && [[ $line = 'nested folder/file.txt' ]]; }\"";
    DWORD length = GetCurrentDirectoryW(32768, root);
    PSID sid = NULL;
    HRESULT hr;
    int failed = 1;
    if (!length || length >= 32768 ||
        GetFileAttributesW(L"repo\\.git\\HEAD") == INVALID_FILE_ATTRIBUTES ||
        GetFileAttributesW(L"runtime\\mingw64\\bin\\git.exe") == INVALID_FILE_ATTRIBUTES ||
        GetFileAttributesW(L"runtime\\usr\\bin\\msys-pipe.exe") == INVALID_FILE_ATTRIBUTES)
        return 1;
    DWORD rc = prepare_test_access(root);
    if (rc != ERROR_SUCCESS) {
        fwprintf(stderr, L"Cannot prepare access to the test repository (%lu)\n", rc);
        return 1;
    }
    swprintf(name, 64, L"GitSmoke.%lu.%llu", GetCurrentProcessId(), GetTickCount64());
    hr = CreateAppContainerProfile(name, name, L"Temporary Git smoke test", NULL, 0, &sid);
    if (FAILED(hr)) {
        fwprintf(stderr, L"Cannot create temporary AppContainer (0x%lx)\n", (DWORD)hr);
        return 1;
    }
    rc = allow_fixture_read(root, sid);
    if (rc != ERROR_SUCCESS)
        fwprintf(stderr, L"Cannot grant fixture access (%lu)\n", rc);
    else {
        BOOL git_ok = check_child(sid, L"runtime\\mingw64\\bin\\git.exe", git);
        BOOL msys_ok = check_child(sid, L"runtime\\usr\\bin\\msys-pipe.exe", msys);
        BOOL status_ok = check_child(sid, L"runtime\\mingw64\\bin\\git.exe", status);
        BOOL bash_ok = check_child(sid, L"runtime\\usr\\bin\\bash.exe", bash);
        BOOL shell_ok = check_child(sid, L"runtime\\usr\\bin\\sh.exe", shell);
        failed = !git_ok || !msys_ok || !status_ok || !bash_ok || !shell_ok;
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
