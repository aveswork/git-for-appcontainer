/* Exercise fork, pipe and child exit status through the staged MSYS2 DLL. */
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>

int main(void)
{
    int ends[2], status = 0;
    char data[3] = {0};
    if (pipe(ends))
        return 11;
    pid_t child = fork();
    if (child < 0)
        return 12;
    if (!child) {
        close(ends[0]);
        _exit(write(ends[1], "ok", 2) == 2 ? 0 : 13);
    }
    close(ends[1]);
    ssize_t received = read(ends[0], data, 2);
    close(ends[0]);
    if (waitpid(child, &status, 0) != child || !WIFEXITED(status) || WEXITSTATUS(status))
        return 14;
    return received == 2 && !strcmp(data, "ok") ? 0 : 15;
}
