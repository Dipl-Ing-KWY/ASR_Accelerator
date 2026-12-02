#define _XOPEN_SOURCE 700
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>

static int next_line(int master, char *line, size_t capacity)
{
    struct pollfd read_fd = { .fd = master, .events = POLLIN };
    size_t used = 0;
    while (used + 1 < capacity && poll(&read_fd, 1, 3000) == 1) {
        char byte;
        if (read(master, &byte, 1) != 1)
            return -1;
        if (byte == '\n') {
            line[used] = '\0';
            puts(line);
            return 0;
        }
        line[used++] = byte;
    }
    return -1;
}

int main(int argc, char **argv)
{
    char line[2048], cmd[400], instance[65];
    char *value, *end;
    int master, keep_open, status = 1;
    pid_t pid;
    if (argc != 2 || (master = posix_openpt(O_RDWR | O_NOCTTY)) < 0 ||
        grantpt(master) || unlockpt(master))
        return 2;
    char *slave = ptsname(master);
    if (slave == NULL || (keep_open = open(slave, O_RDWR | O_NOCTTY)) < 0)
        return 2;
    pid = fork();
    if (pid < 0)
        return 2;
    if (pid == 0) {
        close(master);
        close(keep_open);
        execl(argv[1], argv[1], "--mock-pty", slave, (char *)NULL);
        _exit(127);
    }
    if (next_line(master, line, sizeof line) || !strstr(line, "\"type\":\"hello\""))
        goto cleanup;
    value = strstr(line, "\"instance\":\"");
    if (value == NULL)
        goto cleanup;
    value += strlen("\"instance\":\"");
    end = strchr(value, '"');
    if (end == NULL || end == value || end - value >= (long)sizeof instance)
        goto cleanup;
    memcpy(instance, value, (size_t)(end - value));
    instance[end - value] = '\0';
    int len = snprintf(cmd, sizeof cmd,
                       "{\"v\":1,\"instance\":\"%s\",\"id\":\"arm-start\",\"op\":\"start\",\"profile\":\"mock_finite_1s\"}\n",
                       instance);
    if (len <= 0 || len >= (int)sizeof cmd || write(master, cmd, (size_t)len) != len)
        goto cleanup;
    int accepted = 0, final = 0;
    for (int event = 0; event < 12; ++event) {
        if (next_line(master, line, sizeof line))
            goto cleanup;
        if (strstr(line, "\"type\":\"reply\"") && strstr(line, "\"id\":\"arm-start\"") &&
            strstr(line, "\"ok\":true"))
            accepted++;
        if (strstr(line, "\"type\":\"final\"")) {
            if (!strstr(line, "\"text\":\"串口原型有限会话。\""))
                goto cleanup;
            final++;
        }
        if (strstr(line, "\"outcome\":\"COMPLETED\"") && strstr(line, "\"type\":\"state\"")) {
            if (accepted == 1 && final == 1) {
                puts("ARM32_PTY_MOCK_PASS");
                status = 0;
            }
            break;
        }
    }
cleanup:
    kill(pid, SIGTERM);
    waitpid(pid, NULL, 0);
    close(keep_open);
    close(master);
    return status;
}
