#include <ft2build.h>
#include FT_FREETYPE_H
#include FT_MODULE_H
#include FT_MULTIPLE_MASTERS_H
#include FT_DRIVER_H
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int main(int argc, char **argv) {
    FT_Library lib;
    FT_Face face;
    if ((argc != 6 && argc != 7) || FT_Init_FreeType(&lib)) return 2;
    FT_UInt version = strcmp(argv[4], "full") ? 40 : 35;
    if (FT_Property_Set(lib, "truetype", "interpreter-version", &version) || FT_New_Face(lib, argv[1], atoi(argv[2]), &face)) return 2;
    if (argc == 7) {
        FT_MM_Var *mm;
        if (FT_Get_MM_Var(face, &mm)) return 2;
        FT_Fixed *coords = calloc(mm->num_axis, sizeof(*coords));
        if (!coords) return 2;
        for (unsigned i = 0; i < mm->num_axis; ++i) coords[i] = mm->axis[i].def;
        for (char *p = strtok(argv[6], ","); p; p = strtok(NULL, ",")) {
            if (strlen(p) < 6 || p[4] != '=') return 2;
            FT_ULong tag = FT_MAKE_TAG(p[0], p[1], p[2], p[3]);
            for (unsigned i = 0; i < mm->num_axis; ++i)
                if (mm->axis[i].tag == tag) coords[i] = (FT_Fixed)llround(strtod(p + 5, NULL) * 65536.);
        }
        if (FT_Set_Var_Design_Coordinates(face, mm->num_axis, coords)) return 1;
        free(coords);
        FT_Done_MM_Var(lib, mm);
    }
    FT_Int32 flags = FT_LOAD_NO_BITMAP | FT_LOAD_NO_AUTOHINT | FT_LOAD_TARGET_NORMAL;
    if (!strcmp(argv[4], "none")) flags |= FT_LOAD_NO_HINTING;
    FT_F26Dot6 size = lround(strtod(argv[3], NULL) * 64.);
    for (long id = 0; id < face->num_glyphs; id += atoi(argv[5])) {
        if (FT_Set_Char_Size(face, size, size, 72, 72) ||
            FT_Load_Glyph(face, id, flags)) {
            printf("%ld error\n", id);
            continue;
        }
        FT_Outline *o = &face->glyph->outline;
        printf("%ld", id);
        for (int i = 0, c = 0; i < o->n_points; ++i) {
            int last = c < o->n_contours && o->contours[c] == i;
            c += last;
            printf(" %ld %ld %d", o->points[i].x, o->points[i].y, (o->tags[i] & 1) + 2 * last);
        }
        printf("\n");
    }
    return 0;
}
