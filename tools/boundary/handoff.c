/* Single-user SGE supervisor. Link statically for the node ABI.
 * handoff_release.h is generated from the site-specific pinned policy.
 * The production candidate has a validation-only entry point. */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include "sha256.h"
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <sys/xattr.h>
#include <time.h>
#include <unistd.h>

struct file_pin { const char *path, *digest; };
#include <handoff_release.h>
#if defined(FIELD_ENV_ONLY) && !defined(FIELD_WAIT_V3)
#error diagnostic requires the pinned Direct Wait bundle
#endif
#if defined(OPEN_D_CANDIDATE_V1) && (defined(FIELD_WAIT_V3) || defined(FIELD_ENV_ONLY))
#error incompatible production and rehearsal policies
#endif
#if !defined(FIELD_ENV_ONLY) && !defined(OPEN_D_CANDIDATE_V1)
#ifdef FIELD_WAIT_V3
static const char rehearsal_digest[] = "28a0da2463b6da0a4861411f4e94e7b36903cbce7b481d7f22a70db6ce264a23";
#else
static const char rehearsal_digest[] =
    "e9c275951b7db44c6050ed4a1d0ddb49235ea1cb8af1a37211901f3f2d23cae5";
#endif

#endif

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

/* Linux x86-64 uses the native struct timespec for this syscall. */
static int monotonic_now(struct timespec *now)
{
    return syscall(SYS_clock_gettime, CLOCK_MONOTONIC, now) == 0;
}

static int run_child(char **argv, char **envp, int logfd, char pins[3][65])
{
    struct timespec start, now, interval = {0, 50000000};
    if (!monotonic_now(&start)) return 0;
    int receipt[2];
    if (pipe(receipt)) return 0;
    pid_t parent = getpid(), child = fork();
    if (child < 0) { close(receipt[0]); close(receipt[1]); return 0; }
    if (!child) {
        close(receipt[0]);
        int in = open("/dev/null", O_RDONLY);
        if (prctl(PR_SET_PDEATHSIG, SIGKILL) || getppid() != parent || in < 0 ||
            dup2(in, 0) < 0 || dup2(logfd, 1) < 0 || dup2(logfd, 2) < 0) _exit(4);
        if (in > 2) close(in);
        close(logfd);
        if (dup2(receipt[1], 3) < 0) _exit(4);
        if (receipt[1] != 3) close(receipt[1]);
        char **clean = observation_env(envp);
        char *args[] = {(char *)python, "-I", "-S", "-B", "-c",
            "import sys;sys.path.insert(0,sys.argv.pop(1));"
            "from ai_chem_input.submission.handoff import main;sys.exit(main())",
            (char *)source, argv[0],argv[1],argv[2],argv[3],argv[4],argv[5],NULL};
        if (clean) execve(python, args, clean);
        _exit(4);
    }
    close(receipt[1]);
    int status;
    for (;;) {
        if (!monotonic_now(&now)) break;
        time_t seconds = now.tv_sec - start.tv_sec;
        if (seconds > 300 || (seconds == 300 && now.tv_nsec >= start.tv_nsec)) break;
        pid_t done = waitpid(child, &status, WNOHANG);
        if (done == child) {
            char prefix[192], actual[400];
            int length = snprintf(prefix, sizeof prefix, "%s %s %s ", argv[4], argv[3], argv[5]);
            int ok = WIFEXITED(status) && WEXITSTATUS(status) == 42 && length > 0 &&
                     length < (int)sizeof prefix && !fcntl(receipt[0], F_SETFL, O_NONBLOCK) &&
                     read(receipt[0], actual, sizeof actual) == length + 3*65 &&
                     !memcmp(prefix, actual, (size_t)length);
            for (int i = 0; ok && i < 3; ++i) {
                const char *start_pin = actual + length + i*65;
                memcpy(pins[i], start_pin, 64);
                pins[i][64] = 0;
                ok = strspn(pins[i], "0123456789abcdef") == 64 &&
                     start_pin[64] == (i == 2 ? '\n' : ' ');
            }
            close(receipt[0]);
            return ok;
        }
        if (done < 0 && errno != EINTR) { close(receipt[0]); return 0; }
        nanosleep(&interval, NULL);
    }
    close(receipt[0]);
    kill(child, SIGKILL);
    while (waitpid(child, &status, 0) < 0 && errno == EINTR) {}
    return 0;
}

static int allocation_matches(char pins[3][65])
{
    const char *job = getenv("JOB_ID"), *tmp = getenv("TMPDIR");
    char path[PATH_MAX], link[PATH_MAX];
    if (!job || !*job || strspn(job, "0123456789") != strlen(job) || !tmp) return 0;
    struct stat st;
    char canonical[PATH_MAX];
    if (!realpath(tmp, canonical) || strcmp(tmp, canonical) || lstat(tmp, &st) ||
        !S_ISDIR(st.st_mode) || st.st_uid != job_uid || (st.st_mode & 022)) return 0;
    DIR *dir = opendir(tmp);
    if (!dir) return 0;
    int ok = 1;
    while (ok) {
        errno = 0;
        struct dirent *de = readdir(dir);
        if (!de) { ok = !errno; break; }
        ok = !strcmp(de->d_name, ".") || !strcmp(de->d_name, "..") ||
             !strcmp(de->d_name, "machines") || !strcmp(de->d_name, "rsh");
    }
    closedir(dir);
    if (!ok) return 0;
    const char *names[] = {"config", "pe_hostfile"};
    for (int i = 0; i < 2; ++i)
        if (snprintf(path, sizeof path, "%s/%s.1/%s", spool_root, job, names[i]) >= (int)sizeof path ||
            !digest_matches(path, pins[i])) return 0;
    if (snprintf(path, sizeof path, "%s/machines", tmp) >= (int)sizeof path ||
        !digest_matches(path, pins[2]) ||
        snprintf(path, sizeof path, "%s/rsh", tmp) >= (int)sizeof path) return 0;
    ssize_t n = readlink(path, link, sizeof link);
    return n == (ssize_t)strlen(wrapper_target) && n < (ssize_t)sizeof link &&
           !memcmp(link, wrapper_target, (size_t)n);
}

#ifndef FIELD_ENV_ONLY
#if defined(FIELD_WAIT_V3) || defined(OPEN_D_CANDIDATE_V1)
#include "wait_receipt.h"
#endif

static int handoff(char **envp, char **argv, char pins[3][65], const char *logpath)
{
    char cwd[PATH_MAX], shell[PATH_MAX];
    if (!getcwd(cwd, sizeof cwd) || strcmp(cwd, job_cwd) ||
        !digest_matches("./run.sh", script_digest) ||
#ifndef OPEN_D_CANDIDATE_V1
        strcmp(script_digest, rehearsal_digest) ||
#endif
        !realpath("/bin/bash", shell) || strcmp(shell, shell_path) ||
        !exact_path(shell, 0, 1) || !digest_matches(shell, shell_digest)) return 4;
    /* Both modes pass the original environment and exact script argv.
     * Only the wait-mode rehearsal forks a payload child. */
    char *args[] = {"/bin/bash", "./run.sh", NULL};
#if defined(FIELD_WAIT_V3) || defined(OPEN_D_CANDIDATE_V1)
    char measurement[65];
    if (!file_digest(logpath,measurement)) return 125;
#ifdef OPEN_D_CANDIDATE_V1
    unsigned int deadline = production_wall_seconds;
#else
    unsigned int deadline = 60;
#endif
    struct wait_sample sample = measure_exit("/bin/bash",args,envp,deadline);
    char json[2048];
    int n = snprintf(json,sizeof json,
#ifdef OPEN_D_CANDIDATE_V1
        "{\"schema_version\":1,\"mode\":\"node134_open_d_candidate_v1\","
        "\"candidate_sha256\":\"%s\",\"shell_sha256\":\"%s\",\"script_sha256\":\"%s\","
#else
        "{\"schema_version\":3,\"rehearsal\":\"node134_direct_wait_v3\","
#endif
        "\"job\":\"%s\",\"token\":\"%s\",\"manifest_sha256\":\"%s\","
        "\"policy_sha256\":\"%s\",\"entry_sha256\":\"%s\","
        "\"measurement_sha256\":\"%s\",\"allocation_sha256\":[\"%s\",\"%s\",\"%s\"],"
        "\"supervisor_pid\":%ld,\"child_pid\":%ld,\"kind\":\"%s\",\"wait_status\":%d,\"value\":%d}\n",
#ifdef OPEN_D_CANDIDATE_V1
        production_candidate_sha, shell_digest, script_digest,
#endif
        getenv("JOB_ID"),argv[4],argv[5],argv[3],argv[1],measurement,pins[0],pins[1],pins[2],
        (long)getpid(),(long)sample.child,sample.kind,sample.status,sample.value);
    if (n < 0 || n >= (int)sizeof json || !publish_exit(log_dir,argv[4],json)) return 125;
    return !strcmp(sample.kind,"exited") ? sample.value : 125;
#else
    (void)argv; (void)pins; (void)logpath;
    execve("/bin/bash", args, envp);
    return 4;
#endif
}

#endif

#ifdef OPEN_D_CANDIDATE_V1
#include "open_d_fds.h"
#endif

int main(int argc, char **argv, char **envp)
{
    char host[256] = {0}, self[PATH_MAX], logpath[PATH_MAX];
    if (argc != 6 || getuid() != job_uid || !job_uid || geteuid() != job_uid ||
        getgid() != getegid() || gethostname(host, sizeof host-1) || strcmp(host, node) ||
        !realpath("/proc/self/exe", self) || strcmp(self, argv[0]) ||
        !exact_path(self, 0, 0) || !digest_matches(self, argv[1]) ||
        strcmp(argv[3], policy_digest) || !exact_path(argv[2], 0, 0) ||
        !digest_matches(argv[2], policy_digest) || strlen(argv[4]) != 32 ||
        strspn(argv[4], "0123456789abcdef") != 32 || !release_matches()) return 4;
    for (int fd = 0; fd <= 2; ++fd) if (fcntl(fd, F_GETFD) < 0) return 4;
#ifdef OPEN_D_CANDIDATE_V1
    if (!production_stdio()) {
        fputs("OPEN_D_STDIO_UNVERIFIED\n",stderr);
        return 4;
    }
#endif
    struct stat logs;
    if (!exact_path(log_dir, 1, 0) || stat(log_dir, &logs) || logs.st_uid != job_uid ||
        (logs.st_mode & 077)) return 4;
    if (snprintf(logpath, sizeof logpath, "%s/%s.measurement", log_dir, argv[4]) >=
        (int)sizeof logpath) return 4;
    int logfd = open(logpath, O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW|O_CLOEXEC, 0600);
    if (logfd < 0) return 4;
    char pins[3][65];
    int measured = run_child(argv, envp, logfd, pins);
#if defined(FIELD_WAIT_V3) || defined(OPEN_D_CANDIDATE_V1)
    if (fsync(logfd)) measured = 0;
#endif
    close(logfd);
    if (!measured || !release_matches() || !digest_matches(argv[2], policy_digest)) return 4;
    for (size_t i = 0; i < sizeof runtime_files / sizeof runtime_files[0]; ++i)
        if (!exact_path(runtime_files[i].path, 0, 1) ||
            !digest_matches(runtime_files[i].path, runtime_files[i].digest)) return 4;
    for (size_t i = 0; i < sizeof payload / sizeof payload[0]; ++i)
        if (!digest_matches(payload[i].path, payload[i].digest)) return 4;
    if (!allocation_matches(pins)) return 4;
#ifdef OPEN_D_CANDIDATE_V1
    for (size_t i=0; i<sizeof production_operands/sizeof production_operands[0]; ++i) {
        char target[PATH_MAX];
        if (!realpath(production_operands[i].spelling,target) ||
            strcmp(target,production_operands[i].path) || !exact_path(target,0,1) ||
            access(target,X_OK) || !digest_matches(target,production_operands[i].sha)) return 4;
    }
    /* There is no approved production release or rank containment contract.
     * No CLI option, policy field or successful validator can select handoff here. */
    (void)handoff;
    fputs("OPEN_D_PRODUCTION_RELEASE_PENDING\n", stderr);
    return 4;
#elif defined(FIELD_ENV_ONLY)
    return 0;  /* observation complete; this build contains no payload handoff */
#else
    return handoff(envp,argv,pins,logpath);
#endif
}
