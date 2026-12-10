/* Non-scientific witness, one exclusive private file per rank/subcase.
 * No shell, subprocess, or signal sender. Original stdout/stderr remain open. */
#define _GNU_SOURCE
#include <mpi.h>
#include <fcntl.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static volatile sig_atomic_t received;
static void note_signal(int sig) { received = sig; }

static int snapshot(FILE *out,const char *path,const char *label) {
    FILE *in = fopen(path,"r");
    if (!in) return 0;
    char line[4096];
    while (fgets(line,sizeof line,in)) {
        if (!strchr(line,'\n') || fprintf(out,"%s %s",label,line) < 0) {
            fclose(in); return 0;
        }
    }
    int ok = !ferror(in);
    return fclose(in) == 0 && ok;
}

int main(int argc, char **argv) {
    int rank, size;
    char host[256] = {0};
    const char *job = getenv("JOB_ID"), *token = getenv("AI_CHEM_RUN_TOKEN");
    if (argc != 2 || (strcmp(argv[1],"rank-failure") && strcmp(argv[1],"signal")) ||
        gethostname(host,sizeof host-1) || strcmp(host,"node134") || !job || !*job ||
        strspn(job,"0123456789") != strlen(job) || !token || strlen(token) != 32 ||
        strspn(token,"abcdef0123456789") != 32) return 90;
    if (MPI_Init(&argc,&argv) != MPI_SUCCESS) return 91;
    if (MPI_Comm_rank(MPI_COMM_WORLD,&rank) != MPI_SUCCESS ||
        MPI_Comm_size(MPI_COMM_WORLD,&size) != MPI_SUCCESS || size != 32) return 92;
    int d = open("rank-evidence",O_RDONLY|O_DIRECTORY|O_NOFOLLOW|O_CLOEXEC);
    struct stat st;
    if (d < 0 || fstat(d,&st) || st.st_uid != getuid() || (st.st_mode & 077)) return 93;
    char name[100];
    snprintf(name,sizeof name,"%s-%s-%02d",token,argv[1],rank);
    int fd = openat(d,name,O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW|O_CLOEXEC,0600);
    close(d);
    if (fd < 0) return 93;
    FILE *out = fdopen(fd,"w");
    if (!out) return 93;
    fprintf(out,"rank=%d size=%d host=%s job=%s token=%s pid=%ld ppid=%ld pgid=%ld case=%s\n",
            rank,size,host,job,token,(long)getpid(),(long)getppid(),(long)getpgrp(),argv[1]);
    fprintf(out,"library_path=%s\n",getenv("LD_LIBRARY_PATH") ? getenv("LD_LIBRARY_PATH") : "<unset>");
    if (!snapshot(out,"/proc/self/stat","stat") || !snapshot(out,"/proc/self/status","status") ||
        !snapshot(out,"/proc/self/maps","map")) return 94;
    for (int i=0; i<=2; ++i) {
        char path[64],target[4096],label[32];
        snprintf(path,sizeof path,"/proc/self/fd/%d",i);
        ssize_t n = readlink(path,target,sizeof target-1);
        if (n < 0 || (size_t)n == sizeof target-1) return 94;
        target[n] = 0;
        fprintf(out,"fd%d %s\n",i,target);
        snprintf(path,sizeof path,"/proc/self/fdinfo/%d",i);
        snprintf(label,sizeof label,"fdinfo%d",i);
        if (!snapshot(out,path,label)) return 94;
    }
    struct sigaction action;
    memset(&action,0,sizeof action);
    action.sa_handler = note_signal;
    sigemptyset(&action.sa_mask);
    int signal_case = !strcmp(argv[1],"signal");
    if (signal_case && sigaction(SIGTERM,&action,NULL)) return 93;
    if (fflush(out) || fsync(fd) || MPI_Barrier(MPI_COMM_WORLD) != MPI_SUCCESS) return 95;
    if (signal_case) {
        for (int i=0; i<20 && !received; ++i) sleep(1);
    }
    if (MPI_Finalize() != MPI_SUCCESS) return 96;
    int code = signal_case ? (received == SIGTERM ? 0 : 97) : (rank == 0 ? 73 : 0);
    fprintf(out,"finalized received=%d planned_exit=%d\n",(int)received,code);
    if (fflush(out) || fsync(fd) || fclose(out)) return 94;
    return code;
}
