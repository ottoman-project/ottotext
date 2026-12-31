#import <Foundation/Foundation.h>
#import <CoreText/CoreText.h>

static int32_t copyUTF8(NSString *value, uint8_t *buffer, int32_t capacity) {
    NSData *data = [value dataUsingEncoding:NSUTF8StringEncoding];
    if (!data || data.length > INT32_MAX) return -1;
    if (buffer && capacity >= (int32_t)data.length)
        [data getBytes:buffer length:data.length];
    return (int32_t)data.length;
}

static const CTFontOptions localOnly = kCTFontOptionsPreventAutoDownload | kCTFontOptionsPreventAutoActivation;

static NSString *utf8(const uint8_t *bytes, int32_t count) {
    return bytes && count > 0 ? [[NSString alloc] initWithBytes:bytes length:count encoding:NSUTF8StringEncoding] : nil;
}

static uint32_t big32(NSData *data, uint64_t at) {
    if (at + 4 > data.length) return 0;
    const uint8_t *p = (const uint8_t *)data.bytes + at;
    return (uint32_t)p[0] << 24 | (uint32_t)p[1] << 16 | (uint32_t)p[2] << 8 | p[3];
}

// Core Text lists variable instances as separate fonts, so find the collection face by its name table.
static int32_t faceIndex(NSURL *url, CTFontRef font) {
    NSData *file = [NSData dataWithContentsOfURL:url options:NSDataReadingMappedAlways error:nil];
    if (!file) return -1;
    if (big32(file, 0) != 'ttcf') return 0;
    NSData *name = CFBridgingRelease(CTFontCopyTable(font, kCTFontTableName, kCTFontTableOptionNoOptions));
    for (uint32_t i = 0; name && i < big32(file, 8) && i < 4096; i++) {
        uint64_t base = big32(file, 12 + 4 * (uint64_t)i);
        uint32_t tables = big32(file, base + 4) >> 16;
        for (uint32_t t = 0; t < tables; t++) {
            uint64_t record = base + 12 + 16 * (uint64_t)t;
            if (big32(file, record) != 'name') continue;
            uint64_t start = big32(file, record + 8), length = big32(file, record + 12);
            if (length == name.length && start + length <= file.length &&
                !memcmp((const uint8_t *)file.bytes + start, name.bytes, length)) return (int32_t)i;
        }
    }
    return -1;
}

static int32_t locate(CTFontRef font, uint8_t *buffer, int32_t capacity, int32_t *index) {
    NSURL *url = CFBridgingRelease(CTFontCopyAttribute(font, kCTFontURLAttribute));
    if (!url.isFileURL) return -1;
    *index = faceIndex(url, font);
    return *index < 0 ? -1 : copyUTF8(url.path, buffer, capacity);
}

int32_t ot_font_families(uint8_t *buffer, int32_t capacity) {
    @autoreleasepool {
        NSArray *names = CFBridgingRelease(CTFontManagerCopyAvailableFontFamilyNames());
        return copyUTF8([[names sortedArrayUsingSelector:@selector(caseInsensitiveCompare:)]
            componentsJoinedByString:@"\n"], buffer, capacity);
    }
}

int32_t ot_font_match(const uint8_t *bytes, int32_t count, int32_t bold, int32_t italic,
                      uint8_t *buffer, int32_t capacity, int32_t *index) {
    @autoreleasepool {
        NSString *family = utf8(bytes, count);
        if (!family || !index) return -1;
        NSDictionary *attributes = @{(__bridge id)kCTFontFamilyNameAttribute:family};
        CTFontDescriptorRef request = CTFontDescriptorCreateWithAttributes((__bridge CFDictionaryRef)attributes);
        CTFontRef base = CTFontCreateWithFontDescriptorAndOptions(request, 12, NULL, localOnly);
        CFRelease(request);
        if (!base) return -1;
        CTFontSymbolicTraits traits = (bold ? kCTFontBoldTrait : 0) | (italic ? kCTFontItalicTrait : 0);
        id font = CFBridgingRelease(CTFontCreateCopyWithSymbolicTraits(base, 0, NULL, traits,
                                                         kCTFontBoldTrait | kCTFontItalicTrait));
        CFRelease(base);
        if (!font) return -1;
        NSString *actual = CFBridgingRelease(CTFontCopyFamilyName((__bridge CTFontRef)font));
        // CoreText can silently substitute another family. Leave fallback to the caller.
        if ([family caseInsensitiveCompare:actual] != NSOrderedSame) return -1;
        return locate((__bridge CTFontRef)font, buffer, capacity, index);
    }
}

static BOOL hasTable(CTFontRef font, CTFontTableTag tag) {
    CFDataRef data = CTFontCopyTable(font, tag, kCTFontTableOptionNoOptions);
    if (data) CFRelease(data);
    return data != NULL;
}

enum { NEEDS_SUBSTITUTION = 1, NEEDS_POSITIONING = 2, NEEDS_COLOR = 4 };

// Some macOS fonts keep outlines in a private format.
static BOOL usable(CTFontRef font, int32_t needs) {
    NSString *name = CFBridgingRelease(CTFontCopyPostScriptName(font));
    if ([name isEqualToString:@"LastResort"]) return NO;
    BOOL images = hasTable(font, 'sbix');
    if (needs & NEEDS_COLOR) return images || hasTable(font, 'COLR');
    return !images && (hasTable(font, 'glyf') || hasTable(font, 'CFF ') || hasTable(font, 'CFF2')) &&
        (!(needs & NEEDS_SUBSTITUTION) || hasTable(font, 'GSUB')) &&
        (!(needs & NEEDS_POSITIONING) || hasTable(font, 'GPOS'));
}

static double plainness(CTFontDescriptorRef font) {
    NSDictionary *traits = CFBridgingRelease(CTFontDescriptorCopyAttribute(font, kCTFontTraitsAttribute));
    NSString *name = CFBridgingRelease(CTFontDescriptorCopyAttribute(font, kCTFontNameAttribute));
    return fabs([traits[(__bridge id)kCTFontWeightTrait] doubleValue]) +
        fabs([traits[(__bridge id)kCTFontWidthTrait] doubleValue]) +
        ([traits[(__bridge id)kCTFontSymbolicTrait] unsignedIntValue] & kCTFontItalicTrait ? 2 : 0) +
        ([name isEqualToString:@"ArialUnicodeMS"] ? 4 : 0);
}

// Fonts already on disk, plainest first. Asking Core Text for fonts that cover a character can
// start downloads when none does, so list the installed ones and check each instead.
static NSArray *installedFonts(void) {
    static NSArray *fonts;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        CTFontCollectionRef collection = CTFontCollectionCreateFromAvailableFonts(NULL);
        NSArray *all = CFBridgingRelease(CTFontCollectionCreateMatchingFontDescriptors(collection));
        CFRelease(collection);
        NSMutableArray *ranked = [NSMutableArray new];
        for (id item in all) {
            NSURL *url = CFBridgingRelease(CTFontDescriptorCopyAttribute((__bridge CTFontDescriptorRef)item, kCTFontURLAttribute));
            if (url.isFileURL && [url checkResourceIsReachableAndReturnError:nil])
                [ranked addObject:@[@(plainness((__bridge CTFontDescriptorRef)item)), item]];
        }
        [ranked sortWithOptions:NSSortStable usingComparator:^NSComparisonResult(NSArray *a, NSArray *b) {
            return [a[0] compare:b[0]];
        }];
        NSMutableArray *ordered = [NSMutableArray new];
        for (NSArray *pair in ranked) [ordered addObject:pair[1]];
        fonts = ordered;
    });
    return fonts;
}

int32_t ot_font_fallback(const uint8_t *bytes, int32_t count, const uint8_t *language, int32_t language_count,
                         int32_t needs, int32_t choice, uint8_t *buffer, int32_t capacity, int32_t *index) {
    @autoreleasepool {
        NSString *text = utf8(bytes, count), *lang = utf8(language, language_count);
        if (!text.length || !index || choice < 0) return -1;
        NSMutableArray *found = [NSMutableArray new];
        // Fonts that shape only with Apple's own tables come after the others.
        NSMutableArray *older = [NSMutableArray new];
        NSMutableSet *seen = [NSMutableSet new];
        void (^add)(CTFontRef) = ^(CTFontRef font) {
            if (!font) return;
            NSString *name = CFBridgingRelease(CTFontCopyPostScriptName(font));
            if (name && ![seen containsObject:name]) {
                if (usable(font, needs)) [found addObject:(__bridge id)font];
                else if (!(needs & NEEDS_COLOR) && usable(font, 0) && hasTable(font, 'morx')) [older addObject:(__bridge id)font];
            }
            if (name) [seen addObject:name];
        };
        CTFontRef bases[2] = { CTFontCreateWithNameAndOptions(CFSTR("Helvetica"), 12, NULL, localOnly),
                               CTFontCreateUIFontForLanguage(kCTFontUIFontSystem, 12, NULL) };
        for (int i = 0; i < 2; i++) {
            if (!bases[i]) continue;
            CTFontRef font = CTFontCreateForStringWithLanguage(bases[i], (__bridge CFStringRef)text,
                CFRangeMake(0, (CFIndex)text.length), (__bridge CFStringRef)lang);
            // PingFang has no readable outlines. Choose the closest regional face that does.
            NSString *name = font ? CFBridgingRelease(CTFontCopyPostScriptName(font)) : nil;
            if ([name containsString:@"PingFang"] && !usable(font, needs)) {
                BOOL simplified = [name containsString:@"SC"];
                CTFontRef other = CTFontCreateWithNameAndOptions(
                    simplified ? CFSTR("HiraginoSansGB-W3") : CFSTR("STHeitiTC-Light"), 12, NULL, localOnly);
                add(other);
                if (other) CFRelease(other);
            }
            add(font);
            if (font) CFRelease(font);
            CFRelease(bases[i]);
        }
        if (choice >= (int32_t)found.count) {
            UTF32Char first = 0;
            NSRange range = [text rangeOfComposedCharacterSequenceAtIndex:0];
            [text getBytes:&first maxLength:4 usedLength:NULL encoding:NSUTF32LittleEndianStringEncoding options:0
                     range:range remainingRange:NULL];
            for (id item in installedFonts()) {
                if (choice < (int32_t)found.count) break;
                CTFontDescriptorRef entry = (__bridge CTFontDescriptorRef)item;
                NSCharacterSet *set = CFBridgingRelease(CTFontDescriptorCopyAttribute(entry, kCTFontCharacterSetAttribute));
                if (![set longCharacterIsMember:first]) continue;
                CTFontRef font = CTFontCreateWithFontDescriptorAndOptions(entry, 12, NULL, localOnly);
                add(font);
                if (font) CFRelease(font);
            }
        }
        [found addObjectsFromArray:older];
        if (choice >= (int32_t)found.count) return -1;
        return locate((__bridge CTFontRef)found[choice], buffer, capacity, index);
    }
}
