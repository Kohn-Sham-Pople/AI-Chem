/* Immediate-child wait boundary. Same process group and unmodified
 * envp for Bash. The close-on-exec pipe distinguishes exec failure from
 * payload exit 125. A dead parent kills its immediate diagnostic child. */
struct wait_sample { pid_t child; int status; const char *kind; int value; };

static struct wait_sample measure_exit(const char *shell, char **args, char **envp, unsigned int seconds)
{
    struct wait_sample s = {0, -1, "supervisor_failure", -1};
    struct timespec start, now, interval = {0, 20000000};
    int pipefd[2];
    if (!seconds || !monotonic_now(&start) || pipe2(pipefd, O_CLOEXEC | O_NONBLOCK)) return s;
    pid_t parent = getpid(), child = fork();
    if (child == 0) {
        close(pipefd[0]);
        if (!prctl(PR_SET_PDEATHSIG, SIGKILL) && getppid() == parent)
            execve(shell, args, envp);
        char error = 'E';
        ssize_t sent;
        do { sent = write(pipefd[1], &error, 1); } while (sent < 0 && errno == EINTR);
        _exit(125);
    }
    close(pipefd[1]);
    if (child > 0) {
        s.child = child;
        int status;
        for (;;) {
            pid_t done = waitpid(child, &status, WNOHANG);
            if (done == child) {
                char error;
                ssize_t n;
                do { n = read(pipefd[0], &error, 1); } while (n < 0 && errno == EINTR);
                if (n == 0 && (WIFEXITED(status) || WIFSIGNALED(status))) {
                    s.status = status;
                    s.kind = WIFEXITED(status) ? "exited" : "signaled";
                    s.value = WIFEXITED(status) ? WEXITSTATUS(status) : WTERMSIG(status);
                }
                break;
            }
            if (done < 0 && errno != EINTR) break;
            if (!monotonic_now(&now) || now.tv_sec - start.tv_sec > (time_t)seconds ||
                (now.tv_sec - start.tv_sec == (time_t)seconds && now.tv_nsec >= start.tv_nsec)) {
                kill(child, SIGKILL);
                while (waitpid(child, &status, 0) < 0 && errno == EINTR) {}
                break;
            }
            nanosleep(&interval, NULL);
        }
    }
    close(pipefd[0]);
    return s;
}

/* Publish complete bytes by hard link in one private directory, without
 * replacing an existing receipt. Crashes can leave .partial for review. */
static int publish_exit(const char *dir, const char *token, const char *json)
{
    char partial[PATH_MAX], final[PATH_MAX];
    if (snprintf(partial,sizeof partial,"%s/%s.exit.partial",dir,token) >= (int)sizeof partial ||
        snprintf(final,sizeof final,"%s/%s.exit.json",dir,token) >= (int)sizeof final) return 0;
    int dfd = open(dir,O_RDONLY|O_DIRECTORY|O_NOFOLLOW|O_CLOEXEC);
    if (dfd < 0) return 0;
    int fd = open(partial,O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW|O_CLOEXEC,0600);
    int ok = fd >= 0;
    size_t n = strlen(json);
    while (ok && n) {
        ssize_t wrote = write(fd,json,n);
        if (wrote < 0 && errno == EINTR) continue;
        if (wrote <= 0) ok = 0;
        else { json += wrote; n -= (size_t)wrote; }
    }
    if (fd >= 0) {
        if (fsync(fd)) ok = 0;
        if (close(fd)) ok = 0;
    }
    if (ok) ok = !link(partial,final) && !fsync(dfd) && !unlink(partial) && !fsync(dfd);
    close(dfd);
    return ok;
}
