#include <stdio.h>
#include <string.h>
#include <unicode/ubrk.h>
#include <unicode/ustring.h>

int main(int argc, char **argv) {
    static char line[1 << 16];
    static UChar wide[1 << 16];
    UErrorCode status = U_ZERO_ERROR;
    UBreakIterator *breaks = ubrk_open(UBRK_LINE, argc > 1 ? argv[1] : "th", NULL, 0, &status);
    if (U_FAILURE(status)) return 1;
    while (fgets(line, sizeof line, stdin)) {
        int32_t bytes = (int32_t)strcspn(line, "\n"), length = 0;
        u_strFromUTF8(wide, 1 << 16, &length, line, bytes, &status);
        ubrk_setText(breaks, wide, length, &status);
        if (U_FAILURE(status)) return 1;
        for (int32_t at = ubrk_next(breaks); at != UBRK_DONE; at = ubrk_next(breaks)) {
            int32_t offset = 0;
            UErrorCode ignored = U_ZERO_ERROR;
            u_strToUTF8(NULL, 0, &offset, wide, at, &ignored);
            printf("%d ", offset);
        }
        putchar('\n');
    }
    ubrk_close(breaks);
    return 0;
}
