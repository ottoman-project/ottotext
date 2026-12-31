/* No hinting, bitmap strikes, LCD filters or gamma transfer. */
#include <ft2build.h>
#include FT_FREETYPE_H
#include FT_MULTIPLE_MASTERS_H
#include <stdio.h>
#include <string.h>
#include <math.h>
#include <stdlib.h>
int main(int argc, char **argv) {
    FT_Library lib;
    FT_Face face;
    if ((argc != 5 && argc != 6) || FT_Init_FreeType(&lib) || FT_New_Face(lib, argv[1], 0, &face)) return 2;
    if (argc == 6) {
        FT_MM_Var *mm;
        if (FT_Get_MM_Var(face, &mm)) return 2;
        FT_Fixed *coords = calloc(mm->num_axis, sizeof(*coords));
        if (!coords) return 2;
        for (unsigned i = 0; i < mm->num_axis; ++i) coords[i] = mm->axis[i].def;
        for (char *p = strtok(argv[5], ","); p; p = strtok(NULL, ",")) {
            if (strlen(p) < 6 || p[4] != '=') return 2;
            FT_ULong tag = FT_MAKE_TAG(p[0], p[1], p[2], p[3]);
            unsigned i = 0;
            while (i < mm->num_axis && mm->axis[i].tag != tag) ++i;
            if (i == mm->num_axis) return 2;
            coords[i] = (FT_Fixed)llround(strtod(p + 5, NULL) * 65536.);
        }
        if (FT_Set_Var_Design_Coordinates(face, mm->num_axis, coords)) return 1;
        free(coords);
        FT_Done_MM_Var(lib, mm);
    }
    if (FT_Set_Pixel_Sizes(face, 0, atoi(argv[3])) ||
        FT_Load_Glyph(face, atoi(argv[2]), FT_LOAD_NO_HINTING | FT_LOAD_NO_BITMAP) ||
        FT_Render_Glyph(face->glyph, FT_RENDER_MODE_NORMAL)) return 1;
    FT_GlyphSlot slot = face->glyph;
    FT_Bitmap bm = slot->bitmap;
    FILE *file = fopen(argv[4], "wb");
    if (!file) return 1;
    for (unsigned y = 0; y < bm.rows; ++y) {
        if (fwrite(bm.buffer + y * bm.pitch, 1, bm.width, file) != bm.width) return 1;
    }
    printf("[%d,%d,%u,%u]\n", slot->bitmap_left, -slot->bitmap_top, bm.width, bm.rows);
    fclose(file);
    FT_Done_Face(face);
    FT_Done_FreeType(lib);
    return 0;
}
