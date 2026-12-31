#include <stdint.h>
#include <time.h>

int64_t ot_bench_cpu_ns(void) {
    const int64_t ns_per_second = 1000000000;
    struct timespec time;
    if (clock_gettime(CLOCK_PROCESS_CPUTIME_ID, &time) != 0)
        return -1;
    return time.tv_sec * ns_per_second + time.tv_nsec;
}

#ifdef __APPLE__
int64_t ot_bench_wall_ns(void) {
    return (int64_t)clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
}
#endif
