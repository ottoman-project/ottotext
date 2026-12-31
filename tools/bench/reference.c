#include <hb.h>
#include <hb-ot.h>
#include <limits.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

enum { ns_per_second = 1000000000, first_span_arg = 6, span_fields = 3 };

typedef struct {
    int start, end;
    hb_direction_t direction;
} Run;

int64_t ot_bench_cpu_ns(void);

static int64_t ns(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (int64_t)t.tv_sec * ns_per_second + t.tv_nsec;
}

static int nonnegative(const char *s) {
    char *end;
    long value = strtol(s, &end, 10);
    return *s && !*end && value >= 0 && value <= INT_MAX ? (int)value : -1;
}

int main(int argc, char **argv) {
    if (argc < first_span_arg || (argc - first_span_arg) % span_fields)
        return 2;
    const int length = (int)strlen(argv[2]);
    const int reps = nonnegative(argv[5]);
    if (reps <= 0)
        return 2;
    const int run_count = argc == first_span_arg ? 1 : (argc - first_span_arg) / span_fields;
    Run *runs = calloc((size_t)run_count, sizeof(*runs));
    if (!runs)
        return 1;
    hb_script_t script = hb_script_from_string(argv[3], -1);
    hb_language_t language = hb_language_from_string(argv[4], -1);
    runs[0] = (Run){0, length, hb_script_get_horizontal_direction(script)};
    for (int arg = first_span_arg; arg < argc; arg += span_fields) {
        Run run = {nonnegative(argv[arg]), nonnegative(argv[arg + 1]),
                   hb_direction_from_string(argv[arg + 2], -1)};
        if (run.start < 0 || run.end < run.start || run.end > length ||
            !HB_DIRECTION_IS_HORIZONTAL(run.direction))
            return 2;
        runs[(arg - first_span_arg) / span_fields] = run;
    }
    hb_blob_t *blob = hb_blob_create_from_file_or_fail(argv[1]);
    if (!blob)
        return 1;
    const int64_t cold = ns();
    hb_face_t *face = hb_face_create(blob, 0);
    hb_font_t *font = hb_font_create(face);
    hb_ot_font_set_funcs(font);
    hb_buffer_t *buffer = hb_buffer_create();
    const char *shapers[] = {"ot", NULL};
    int64_t ready = 0, cpu_start = -1, checksum = 0;
    unsigned glyphs = 0;
    for (int64_t i = 0; i <= reps; ++i) {
        if (i == 1) {
            ready = ns();
            cpu_start = ot_bench_cpu_ns();
        }
        glyphs = 0;
        for (int r = 0; r < run_count; ++r) {
            Run run = runs[r];
            hb_buffer_clear_contents(buffer);
            hb_buffer_set_script(buffer, script);
            hb_buffer_set_language(buffer, language);
            hb_buffer_set_direction(buffer, run.direction);
            hb_buffer_add_utf8(buffer, argv[2] + run.start, run.end - run.start, 0,
                               run.end - run.start);
            if (!hb_shape_full(font, buffer, NULL, 0, shapers))
                return 1;
            unsigned count;
            hb_glyph_position_t *positions = hb_buffer_get_glyph_positions(buffer, &count);
            glyphs += count;
            if (i) {
                checksum += count;
                for (unsigned j = 0; j < count; ++j)
                    checksum += positions[j].x_advance;
            }
        }
    }
    const int64_t cpu_end = ot_bench_cpu_ns();
    const int64_t end = ns();
    if (cpu_start < 0 || cpu_end < cpu_start)
        return 1;
    printf("{\"cold_ns\":%lld,\"warm_ns\":%lld,\"cpu_ns\":%lld,\"checksum\":%lld,\"glyphs\":%u}\n",
           (long long)(ready - cold), (long long)(end - ready), (long long)(cpu_end - cpu_start),
           (long long)checksum, glyphs);
    hb_buffer_destroy(buffer);
    hb_font_destroy(font);
    hb_face_destroy(face);
    hb_blob_destroy(blob);
    free(runs);
    return 0;
}
