/* Test-only entry point for the same file reader and hex comparison as production. */
#define main handoff_main
#include "handoff.c"
#undef main

int main(int argc, char **argv)
{
    if (argc != 3) return 2;
    return digest_matches(argv[1], argv[2]) ? 0 : 1;
}
