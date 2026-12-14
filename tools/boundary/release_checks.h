/* Shared static entry checks. Include after the generated release pins. */
static int exact_path(const char *path, int directory, int site)
{
    char real[PATH_MAX], part[PATH_MAX];
    if (!realpath(path, real) || strcmp(real, path)) return 0;
    if (!directory && (lgetxattr(path, "security.capability", NULL, 0) >= 0 ||
                       (errno != ENODATA && errno != ENOTSUP))) return 0;
    strcpy(part, real);
    for (;;) {
        struct stat st;
        if (lstat(part, &st) || (st.st_uid && (site || st.st_uid != job_uid)) ||
            (st.st_mode & 022) || (directory ? !S_ISDIR(st.st_mode) :
            (!S_ISREG(st.st_mode) || (st.st_mode & 06000)))) return 0;
        if (!strcmp(part, "/")) return 1;
        char *last = strrchr(part, '/');
        if (last == part) part[1] = 0;
        else *last = 0;
        directory = 1;
    }
}

static int file_digest(const char *path, char hex[65])
{
    unsigned char buffer[32768], digest[32];
    struct sha256 ctx;
    int fd = open(path, O_RDONLY | O_NOFOLLOW | O_CLOEXEC | O_NONBLOCK);
    if (fd < 0) return 0;
    struct stat st;
    int ok = !fstat(fd, &st) && S_ISREG(st.st_mode);
    sha256_init(&ctx);
    ssize_t count = 0;
    while (ok && (count = read(fd, buffer, sizeof buffer)) > 0)
        ok = sha256_update(&ctx, buffer, (size_t)count);
    close(fd);
    if (!ok || count < 0) return 0;
    sha256_sum(&ctx, digest);
    for (size_t i = 0; i < sizeof digest; ++i)
        snprintf(hex + 2*i, 3, "%02x", (unsigned)digest[i]);
    return 1;
}

static int digest_matches(const char *path, const char *expected)
{
    char hex[65];
    return file_digest(path, hex) && !strcmp(hex, expected);
}

static int listed_source_tree(const char *path)
{
    if (!exact_path(path, 1, 0)) return 0;
    DIR *dir = opendir(path);
    if (!dir) return 0;
    int ok = 1;
    while (ok) {
        errno = 0;
        struct dirent *de = readdir(dir);
        if (!de) { ok = !errno; break; }
        if (!strcmp(de->d_name, ".") || !strcmp(de->d_name, "..")) continue;
        char child[PATH_MAX];
        struct stat st;
        if (snprintf(child, sizeof child, "%s/%s", path, de->d_name) >= (int)sizeof child ||
            lstat(child, &st)) { ok = 0; break; }
        if (S_ISDIR(st.st_mode)) ok = listed_source_tree(child);
        else {
            ok = 0;
            for (size_t i = 0; i < sizeof release / sizeof release[0]; ++i)
                if (!strcmp(release[i].path, child)) { ok = S_ISREG(st.st_mode); break; }
        }
    }
    closedir(dir);
    return ok;
}

static int preload_matches(void)
{
    const char *config = "/etc/ld.so.preload";
    struct stat st;
    if (!*preload_path) {
        if (lstat(config, &st)) return errno == ENOENT;
        return exact_path(config, 0, 1) && st.st_size == 0;
    }
    /* At build time config_digest was checked against exactly one absolute
     * filename + newline and a node-scoped accounting/maps capture. */
    return exact_path("/etc/ld.so.cache", 0, 1) && digest_matches("/etc/ld.so.cache", cache_digest) &&
           exact_path(config, 0, 1) && digest_matches(config, config_digest) &&
           exact_path(preload_path, 0, 1) && digest_matches(preload_path, preload_digest);
}

static int release_matches(void)
{
    if (!preload_matches() || !listed_source_tree(source)) return 0;
    for (size_t i = 0; i < sizeof release / sizeof release[0]; ++i)
        if (!exact_path(release[i].path, 0, 0) ||
            !digest_matches(release[i].path, release[i].digest)) return 0;
    return 1;
}

static char **observation_env(char **envp)
{
    size_t n = 0;
    while (envp[n]) ++n;
    char **clean = calloc(n + 2, sizeof(*clean));
    if (!clean) return NULL;
    clean[0] = "LC_ALL=C";
    for (size_t i = 0; i < n; ++i) {
        char *eq = strchr(envp[i], '=');
        if (!eq || eq == envp[i]) return NULL;
        for (size_t j = 0; j < i; ++j)
            if (!strncmp(envp[i], envp[j], (size_t)(eq-envp[i])+1)) return NULL;
        if (asprintf(&clean[i+1], "OBS_%s", envp[i]) < 0) return NULL;
    }
    return clean;
}
