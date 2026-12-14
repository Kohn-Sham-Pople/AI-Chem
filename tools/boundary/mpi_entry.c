/* Static single-user preflight. The only entry is the pinned MPI observer. */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/xattr.h>
#include <unistd.h>
#include "sha256.h"
struct file_pin { const char *path, *digest; };
#include <mpi_release.h>
#include "release_checks.h"

int main(int argc, char **argv, char **envp)
{
    char cwd[PATH_MAX];
    struct stat st;
    if (argc != 3 || getuid() != job_uid || geteuid() != job_uid ||
        !getcwd(cwd, sizeof cwd) || strcmp(cwd, job_cwd) ||
        strcmp(argv[2], token) || strlen(argv[1]) != 64 ||
        !lstat("/etc/ld.so.preload", &st) || errno != ENOENT ||
        !exact_path(job_cwd, 1, 0) || !release_matches() ||
        !exact_path(manifest, 0, 0) || !digest_matches(manifest, argv[1]))
        return 4;
    char **clean = observation_env(envp);
    if (!clean) return 4;
    char *args[] = {python, "-I", "-S", "-B", supervisor, argv[1], argv[2], NULL};
    execve(python, args, clean);
    return 4;
}
