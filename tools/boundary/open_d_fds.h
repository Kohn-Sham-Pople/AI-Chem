/* Inspect original direct-entry streams before the validator opens any files.
 * A Bash script descriptor (often fd 255) is created later by Bash. */
static int production_stdio(void)
{
    struct stat input, null_input, output, joined, error;
    char cwd[PATH_MAX];
    if (!getcwd(cwd,sizeof cwd) || strcmp(cwd,job_cwd) ||
        fstat(0,&input) || stat("/dev/null",&null_input) ||
        !S_ISCHR(input.st_mode) || input.st_dev != null_input.st_dev ||
        input.st_ino != null_input.st_ino || (fcntl(0,F_GETFL) & O_ACCMODE) != O_RDONLY ||
        lstat("vasp.stdout",&joined) || !S_ISREG(joined.st_mode) ||
        fstat(1,&output) || fstat(2,&error) ||
        output.st_uid != job_uid || output.st_nlink != 1 ||
        output.st_dev != joined.st_dev || output.st_ino != joined.st_ino ||
        error.st_dev != joined.st_dev || error.st_ino != joined.st_ino) return 0;
    for (int i=1; i<=2; ++i) {
        int flags = fcntl(i,F_GETFL);
        if (flags < 0 || (flags & (O_ACCMODE|O_APPEND|O_NONBLOCK)) != (O_WRONLY|O_APPEND)) return 0;
    }
    DIR *dir = opendir("/proc/self/fd");
    if (!dir) return 0;
    int ok = 1;
    while (ok) {
        errno = 0;
        struct dirent *de = readdir(dir);
        if (!de) { ok = !errno; break; }
        if (!strcmp(de->d_name,".") || !strcmp(de->d_name,"..")) continue;
        char *end;
        long n = strtol(de->d_name,&end,10);
        if (*end || n < 0 || (n > 2 && n != dirfd(dir))) ok = 0;
    }
    closedir(dir);
    return ok;
}
