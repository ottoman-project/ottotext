#include <fontconfig/fontconfig.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;

static int32_t give(const char *value, size_t length, uint8_t *buffer, int32_t capacity) {
    if (length > INT32_MAX) return -1;
    if (buffer && capacity >= (int32_t)length) memcpy(buffer, value, length);
    return (int32_t)length;
}
static const char *text_of(FcPattern *font, const char *object, int which) {
    FcChar8 *value = NULL;
    return FcPatternGetString(font, object, which, &value) == FcResultMatch ? (const char *)value : NULL;
}
static int is_true(FcPattern *font, const char *object) {
    FcBool value = FcFalse;
    return FcPatternGetBool(font, object, 0, &value) == FcResultMatch && value;
}
static int is_one_of(const char *value, const char *const *list) {
    for (; value && *list; ++list) if (!strcmp(value, *list)) return 1;
    return 0;
}

static FcFontSet *installed(void) {
    static FcFontSet *fonts;
    if (fonts) return fonts;
    static const char *const formats[] = {"TrueType", "CFF", NULL}, *const wrappers[] = {"SFNT", "WOFF", "WOFF2", NULL};
    FcFontSet *all = FcConfigGetFonts(NULL, FcSetSystem);
    fonts = FcFontSetCreate();
    for (int i = 0; all && fonts && i < all->nfont; ++i) {
        FcPattern *font = all->fonts[i];
        const char *wrapper = text_of(font, FC_FONT_WRAPPER, 0);
        if (!text_of(font, FC_FILE, 0) || !is_true(font, FC_SCALABLE)) continue;
        if (!is_one_of(text_of(font, FC_FONTFORMAT, 0), formats) || (wrapper && !is_one_of(wrapper, wrappers))) continue;
        FcPatternReference(font);
        if (!FcFontSetAdd(fonts, font)) FcPatternDestroy(font);
    }
    return fonts;
}
// The face within a file. The upper half names a style of a variable font.
static int32_t face_index(FcPattern *font) {
    int index = 0;
    FcPatternGetInteger(font, FC_INDEX, 0, &index);
    return index & 0xffff;
}

static int by_name(const void *a, const void *b) {
    const FcChar8 *left = *(const FcChar8 *const *)a, *right = *(const FcChar8 *const *)b;
    int order = FcStrCmpIgnoreCase(left, right);
    return order ? order : strcmp((const char *)left, (const char *)right);
}
int32_t ot_font_families(uint8_t *buffer, int32_t capacity) {
    pthread_mutex_lock(&lock);
    FcFontSet *fonts = installed();
    int32_t result = -1;
    size_t count = 0, length = 0, most = fonts ? (size_t)fonts->nfont : 0;
    const char **names = calloc(most + 1, sizeof *names);
    for (size_t i = 0; names && i < most; ++i) {
        const char *name = text_of(fonts->fonts[i], FC_FAMILY, 0);
        if (name && *name) names[count++] = name;
    }
    char *joined = NULL;
    if (names && count) {
        qsort(names, count, sizeof *names, by_name);
        size_t kept = 0;
        for (size_t i = 0; i < count; ++i) {
            if (kept && !strcmp(names[kept - 1], names[i])) continue;
            names[kept++] = names[i];
            length += strlen(names[i]) + 1;
        }
        joined = malloc(length);
        size_t at = 0;
        for (size_t i = 0; joined && i < kept; ++i) {
            size_t n = strlen(names[i]);
            memcpy(joined + at, names[i], n);
            joined[at + n] = '\n';
            at += n + 1;
        }
        if (joined) result = give(joined, length - 1, buffer, capacity);
    }
    free(joined);
    free(names);
    pthread_mutex_unlock(&lock);
    return result;
}

static FcPattern *request(const char *family, int bold, int italic) {
    FcPattern *wanted = FcPatternCreate();
    if (!wanted) return NULL;
    if (family) FcPatternAddString(wanted, FC_FAMILY, (const FcChar8 *)family);
    FcPatternAddInteger(wanted, FC_WEIGHT, bold ? FC_WEIGHT_BOLD : FC_WEIGHT_REGULAR);
    FcPatternAddInteger(wanted, FC_SLANT, italic ? FC_SLANT_ITALIC : FC_SLANT_ROMAN);
    FcPatternAddInteger(wanted, FC_WIDTH, FC_WIDTH_NORMAL);
    return wanted;
}
static void complete(FcPattern *wanted) {
    FcConfigSubstitute(NULL, wanted, FcMatchPattern);
    FcDefaultSubstitute(wanted);
}
int32_t ot_font_match(const uint8_t *bytes, int32_t count, int32_t bold, int32_t italic,
                      uint8_t *buffer, int32_t capacity, int32_t *index) {
    if (!bytes || count <= 0 || !index) return -1;
    char *family = strndup((const char *)bytes, (size_t)count);
    if (!family) return -1;
    pthread_mutex_lock(&lock);
    int32_t result = -1;
    FcFontSet *fonts = installed();
    FcPattern *wanted = request(family, bold, italic), *font = NULL;
    if (fonts && wanted) {
        complete(wanted);
        FcResult found = FcResultNoMatch;
        font = FcFontSetMatch(NULL, &fonts, 1, wanted, &found);
    }
    // Fontconfig always finds something. Leave fallback to other families to the caller.
    int same = 0;
    const char *name;
    for (int i = 0; font && !same && (name = text_of(font, FC_FAMILY, i)); ++i)
        same = !FcStrCmpIgnoreCase((const FcChar8 *)name, (const FcChar8 *)family);
    const char *path = same ? text_of(font, FC_FILE, 0) : NULL;
    if (path) {
        *index = face_index(font);
        result = give(path, strlen(path), buffer, capacity);
    }
    if (font) FcPatternDestroy(font);
    if (wanted) FcPatternDestroy(wanted);
    pthread_mutex_unlock(&lock);
    free(family);
    return result;
}

enum { NEEDS_SUBSTITUTION = 1, NEEDS_POSITIONING = 2, NEEDS_COLOR = 4 };
enum { HAS_SUBSTITUTION = 1, HAS_POSITIONING = 2, HAS_IMAGES = 4 };

static uint32_t big32(const uint8_t *p) { return (uint32_t)p[0] << 24 | (uint32_t)p[1] << 16 | (uint32_t)p[2] << 8 | p[3]; }
#define TAG(a, b, c, d) ((uint32_t)(a) << 24 | (uint32_t)(b) << 16 | (uint32_t)(c) << 8 | (uint32_t)(d))
static int read_at(FILE *file, uint32_t at, uint8_t *into, size_t count) {
    return !fseek(file, (long)at, SEEK_SET) && fread(into, 1, count, file) == count;
}
static int tables(const char *path, int32_t index) {
    FILE *file = fopen(path, "rb");
    if (!file) return 0;
    uint8_t head[12], entry[20];
    uint32_t base = 0, first = 12;
    size_t step = 16;
    int has = 0, good = read_at(file, 0, head, sizeof head);
    if (good && big32(head) == TAG('t', 't', 'c', 'f')) {
        good = (uint32_t)index < big32(head + 8) && read_at(file, 12 + 4 * (uint32_t)index, entry, 4);
        if (good) { base = big32(entry); good = read_at(file, base, head, sizeof head); }
    }
    uint32_t count = good ? (uint32_t)head[4] << 8 | head[5] : 0;
    if (good && big32(head) == TAG('w', 'O', 'F', 'F')) {
        good = read_at(file, 12, head, 2);
        count = good ? (uint32_t)head[0] << 8 | head[1] : 0;
        first = 44;
        step = 20;
    } else if (good && big32(head) == TAG('w', 'O', 'F', '2')) {
        has = HAS_SUBSTITUTION | HAS_POSITIONING | HAS_IMAGES;
        count = 0;
    }
    for (uint32_t i = 0; i < count && read_at(file, base + first + i * (uint32_t)step, entry, step); ++i) {
        switch (big32(entry)) {
            case TAG('G', 'S', 'U', 'B'): has |= HAS_SUBSTITUTION; break;
            case TAG('G', 'P', 'O', 'S'): has |= HAS_POSITIONING; break;
            case TAG('s', 'b', 'i', 'x'): case TAG('C', 'B', 'D', 'T'): case TAG('C', 'O', 'L', 'R'): case TAG('S', 'V', 'G', ' '): has |= HAS_IMAGES; break;
        }
    }
    fclose(file);
    return has;
}
static int usable(FcPattern *font, int32_t needs) {
    int color = is_true(font, FC_COLOR);
    if (needs & NEEDS_COLOR ? !color : color || !is_true(font, FC_OUTLINE)) return 0;
    if (!(needs & (NEEDS_SUBSTITUTION | NEEDS_POSITIONING | NEEDS_COLOR))) return 1;
    int has = tables(text_of(font, FC_FILE, 0), face_index(font));
    if (needs & NEEDS_COLOR) return (has & HAS_IMAGES) != 0;
    return (!(needs & NEEDS_SUBSTITUTION) || (has & HAS_SUBSTITUTION)) && (!(needs & NEEDS_POSITIONING) || (has & HAS_POSITIONING));
}

// Fontconfig names regions, not scripts: zh-Hant becomes zh-tw, and sr-Cyrl-RS becomes sr-rs.
static void language_name(const uint8_t *bytes, int32_t count, char *out, size_t room) {
    char tag[64];
    *out = 0;
    if (!bytes || count <= 0 || (size_t)count >= sizeof tag) return;
    memcpy(tag, bytes, (size_t)count);
    tag[count] = 0;
    char *rest = NULL, *language = strtok_r(tag, "-_", &rest), region[3] = "";
    int traditional = 0, simplified = 0;
    for (char *part; (part = strtok_r(NULL, "-_", &rest));) {
        if (!strcasecmp(part, "hant")) traditional = 1;
        else if (!strcasecmp(part, "hans")) simplified = 1;
        else if (strlen(part) == 2 && !*region) memcpy(region, part, 3);
    }
    if (!language) return;
    if (!strcasecmp(language, "zh")) {
        if (simplified || (!*region && !traditional)) memcpy(region, "cn", 3);
        else if (!*region) memcpy(region, "tw", 3);
    }
    snprintf(out, room, *region ? "%s-%s" : "%s", language, region);
    for (char *c = out; *c; ++c) if (*c >= 'A' && *c <= 'Z') *c += 32;
}

static int is_east_asian(const char *language) { return !strncmp(language, "zh", 2) || !strncmp(language, "ja", 2) || !strncmp(language, "ko", 2); }
// Chinese characters look different in each region, and Fontconfig would pick one by chance when no language says which.
// Prefer what the person reads, and else Simplified Chinese, as macOS does.
static int region_is_open(FcChar32 c, const char *language) {
    if (!((c >= 0x3400 && c <= 0x9fff) || (c >= 0xf900 && c <= 0xfaff) || (c >= 0x20000 && c <= 0x3ffff)) || is_east_asian(language)) return 0;
    FcStrSet *usual = FcGetDefaultLangs();
    FcStrList *each = usual ? FcStrListCreate(usual) : NULL;
    int found = 0;
    for (FcChar8 *one; each && (one = FcStrListNext(each));) found |= is_east_asian((const char *)one);
    if (each) FcStrListDone(each);
    if (usual) FcStrSetDestroy(usual);
    return !found;
}

typedef struct { char *path; int32_t index; } Candidate;
typedef struct { Candidate *items; size_t count, room; } Candidates;

static void add(Candidates *list, FcPattern *font) {
    const char *path = text_of(font, FC_FILE, 0);
    int32_t index = face_index(font);
    for (size_t i = 0; i < list->count; ++i) if (list->items[i].index == index && !strcmp(list->items[i].path, path)) return;
    if (list->count == list->room) {
        size_t room = list->room ? list->room * 2 : 16;
        Candidate *items = realloc(list->items, room * sizeof *items);
        if (!items) return;
        list->items = items;
        list->room = room;
    }
    char *copy = strdup(path);
    if (copy) list->items[list->count++] = (Candidate){copy, index};
}
// The usable fonts for a text, best first. Those that have only its first character come last.
static Candidates search(const uint8_t *bytes, int32_t count, const char *language, int32_t needs) {
    Candidates list = {0};
    FcFontSet *fonts = installed();
    FcCharSet *characters = FcCharSetCreate();
    FcPattern *wanted = request(NULL, 0, 0);
    FcFontSet *sorted = NULL;
    FcChar32 first = 0;
    for (int32_t at = 0; characters && at < count;) {
        FcChar32 c;
        int used = FcUtf8ToUcs4(bytes + at, &c, count - at);
        if (used <= 0) break;
        if (!at) first = c;
        FcCharSetAddChar(characters, c);
        at += used;
    }
    if (fonts && characters && wanted && first) {
        if (region_is_open(first, language)) language = "zh-cn";
        FcPatternAddCharSet(wanted, FC_CHARSET, characters);
        if (*language) FcPatternAddString(wanted, FC_LANG, (const FcChar8 *)language);
        FcPatternAddBool(wanted, FC_COLOR, needs & NEEDS_COLOR ? FcTrue : FcFalse);
        FcPatternAddString(wanted, FC_FAMILY, (const FcChar8 *)(needs & NEEDS_COLOR ? "emoji" : "sans-serif"));
        complete(wanted);
        FcResult found = FcResultNoMatch;
        sorted = FcFontSetSort(NULL, &fonts, 1, wanted, FcFalse, NULL, &found);
    }
    for (int whole = 1; sorted && whole >= 0; --whole) {
        for (int i = 0; i < sorted->nfont; ++i) {
            FcCharSet *has = NULL;
            if (FcPatternGetCharSet(sorted->fonts[i], FC_CHARSET, 0, &has) != FcResultMatch || !FcCharSetHasChar(has, first)) continue;
            if (FcCharSetIsSubset(characters, has) == whole && usable(sorted->fonts[i], needs)) add(&list, sorted->fonts[i]);
        }
    }
    if (sorted) FcFontSetSortDestroy(sorted);
    if (wanted) FcPatternDestroy(wanted);
    if (characters) FcCharSetDestroy(characters);
    return list;
}

int32_t ot_font_fallback(const uint8_t *bytes, int32_t count, const uint8_t *language, int32_t language_count,
                         int32_t needs, int32_t choice, uint8_t *buffer, int32_t capacity, int32_t *index) {
    // The caller asks for one candidate after another, so keep the last search.
    static Candidates last;
    static uint8_t *text;
    static int32_t length, last_needs;
    static char last_name[72];
    if (!bytes || count <= 0 || !index || choice < 0) return -1;
    char name[72];
    language_name(language, language_count, name, sizeof name);
    pthread_mutex_lock(&lock);
    if (!text || length != count || memcmp(text, bytes, (size_t)count) || last_needs != needs || strcmp(last_name, name)) {
        for (size_t i = 0; i < last.count; ++i) free(last.items[i].path);
        free(last.items);
        free(text);
        last = search(bytes, count, name, needs);
        text = malloc((size_t)count);
        if (text) memcpy(text, bytes, (size_t)count);
        length = count;
        last_needs = needs;
        memcpy(last_name, name, sizeof name);
    }
    int32_t result = -1;
    if ((size_t)choice < last.count) {
        *index = last.items[choice].index;
        result = give(last.items[choice].path, strlen(last.items[choice].path), buffer, capacity);
    }
    pthread_mutex_unlock(&lock);
    return result;
}
