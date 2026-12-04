/* Direct SGE binary entry. Build statically on the target ABI with a fixed,
 * trusted Python installation. Never start a shell in the job environment. */
#define _POSIX_C_SOURCE 200809L
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <sys/stat.h>

#ifndef BOUNDARY_PYTHON
#error "Set BOUNDARY_PYTHON to the reviewed absolute interpreter path"
#endif

#ifndef BOUNDARY_SOURCE
#error "Set BOUNDARY_SOURCE to the reviewed absolute package root containing ai_chem_input"
#endif

/* Reject symlinks and writable ancestors, including the interpreter itself.
 * The deployment must also protect Python's stdlib and the package subtree. */
static int protected_path(const char *path, int directory)
{
    char *s = strdup(path);
    struct stat st;
    if (!s || s[0] != '/') return 0;
    for (char *c = s+1; ; ++c) {
        if (*c && *c != '/') continue;
        int last = !*c;
        *c = '\0';
        if (lstat(s, &st) || st.st_uid || (st.st_mode & 022) ||
            ((directory || !last) ? !S_ISDIR(st.st_mode) : !S_ISREG(st.st_mode)))
            return 0;
        if (last) break;
        *c = '/';
    }
    free(s);
    return 1;
}

int main(int argc, char **argv, char **envp)
{
    if (argc != 6 || BOUNDARY_PYTHON[0] != '/' || getuid() != geteuid()
            || getgid() != getegid() || geteuid() == 0
            || !protected_path(BOUNDARY_PYTHON, 0) || !protected_path(BOUNDARY_SOURCE, 1))
        return 4;
    size_t n = 0;
    while (envp[n]) ++n;
    char **clean = calloc(n + 2, sizeof(*clean));
    if (!clean) return 4;
    clean[0] = "LC_ALL=C";
    /* Forward the observations as inert data, including the complete PATH.
     * In particular the Python ELF loader cannot consume the job's LD_*.
     * Duplicate environment names are ambiguous; reject them before exec. */
    for (size_t i = 0; i < n; ++i) {
        char *eq = strchr(envp[i], '=');
        if (!eq || eq == envp[i]) return 4;
        size_t len = (size_t)(eq - envp[i]) + 1;
        for (size_t j = 0; j < i; ++j)
            if (strncmp(envp[i], envp[j], len) == 0) return 4;
        clean[i+1] = malloc(strlen(envp[i]) + sizeof("OBS_"));
        if (!clean[i+1]) return 4;
        strcpy(clean[i+1], "OBS_");
        strcat(clean[i+1], envp[i]);
    }
    char *args[] = { BOUNDARY_PYTHON, "-I", "-S", "-B", "-c",
        "import sys;sys.path.insert(0,sys.argv.pop(1));"
        "from ai_chem_input.submission.boundary import main;sys.exit(main())",
        BOUNDARY_SOURCE, argv[0], argv[1], argv[2],
        argv[3], argv[4], argv[5], NULL };
    execve(BOUNDARY_PYTHON, args, clean);
    perror("boundary interpreter");
    return 4;
}
