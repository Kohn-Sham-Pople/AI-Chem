/* Test entry only. Exercise the same wait and exclusive publication as the
 * static field entry, with harmless shell exit/signal cases. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <signal.h>
#include <stdio.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/wait.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>
static int monotonic_now(struct timespec *t) {
    return syscall(SYS_clock_gettime, CLOCK_MONOTONIC, t) == 0;
}
#include "wait_receipt.h"

int main(int argc, char **argv, char **envp) {
    if (argc != 4) return 2;
    const char *shell = !strcmp(argv[3],"noexec") ? "/nonexistent/rehearsal" : "/bin/sh";
    char *args[] = {"sh","-c",argv[3],NULL};
    struct wait_sample s = measure_exit(shell,args,envp,60);
    if (!strcmp(argv[3],"exit 9")) _exit(9); /* simulated loss after wait */
    char record[128];
    snprintf(record,sizeof record,"%s %d %d",s.kind,s.status,s.value);
    return publish_exit(argv[1],argv[2],record) ? 0 : 1;
}
