#import <AppKit/AppKit.h>

#import <ImageIO/ImageIO.h>
#import <UniformTypeIdentifiers/UniformTypeIdentifiers.h>
#include <math.h>
#include <stdio.h>
#include "platform.h"

static _Thread_local char error_text[512];
static int32_t fail(NSString *text) {
    snprintf(error_text, sizeof error_text, "%s", text.UTF8String ?: "macOS backend failure");
    return -1;
}
const char *ot_error(void) { return error_text; }
static NSString *string(const uint8_t *bytes, int32_t count) {
    if (count < 0 || (!bytes && count)) return nil;
    return [[NSString alloc] initWithBytes:bytes length:(NSUInteger)count encoding:NSUTF8StringEncoding];
}
@class OTState;
@interface OTView : NSView
@property(nonatomic, weak) OTState *owner;
@end
@interface OTAxisSlider : NSSlider
@property(nonatomic, strong) NSTextField *readout;
@end
@implementation OTAxisSlider
@end
@interface OTEditor : NSTextView
@end
@implementation OTEditor
- (void)drawRect:(NSRect)rect {
    [super drawRect:rect];
    if (self.string.length) return;
    [@"Type or paste text to preview it" drawAtPoint:NSMakePoint(self.textContainerInset.width + self.textContainer.lineFragmentPadding,
        self.textContainerInset.height) withAttributes:@{NSFontAttributeName: self.font, NSForegroundColorAttributeName: NSColor.placeholderTextColor}];
}
@end
@interface OTState : NSObject <NSWindowDelegate, NSTextViewDelegate, NSTextFieldDelegate, NSMenuDelegate, NSDraggingDestination> {
@public
    NSWindow *window;
    OTView *preview;
    OTEditor *input;
    NSTextField *summary, *hint, *sizeValue;
    NSTextField *fontName, *fallback, *scriptName, *direction, *position, *positionLabel;
    NSPopUpButton *samples, *preferred;
    NSSlider *size;
    NSButton *overlays, *origins;
    NSSegmentedControl *styles, *alignment;
    int32_t pressed;
    NSPopUpButton *addFont, *direction2, *hinting;
    NSPanel *charactersPanel, *shapePanel;
    NSPopUpButton *lineStyle, *raise, *emphasis, *digits, *overflow, *hyphens, *highlightMode, *shape;
    NSButton *lineColored, *emphasisOpen, *emphasisColored, *combine, *gpuShaping;
    NSTextField *tabStops, *pathField, *pathNote;
    NSMutableArray<NSNumber *> *stops;
    int32_t takenKind;
    NSMutableArray<NSArray *> *addedFiles;
    NSString *takenName;
    NSComboBox *language;
    NSString *shownLanguage;
    BOOL languageEdited, quiet;
    CGFloat scroll;
    NSMutableArray<NSDictionary *> *glyphs;
    NSPopUpButton *justify, *lineBreaks, *lineLimit, *palette, *punctuation;
    NSButton *autospace;
    OTAxisSlider *highlight;
    NSPanel *paragraphPanel;
    NSStackView *paragraphControls, *paletteRow;
    NSMutableArray<OTAxisSlider *> *spacing;
    NSButton *ruby;
    NSPanel *effectsPanel;
    NSPopUpButton *fill, *box;
    NSMutableArray<OTAxisSlider *> *effects;
    NSMutableArray<NSColorWell *> *colors;
    NSSavePanel *savePanel;
    NSURL *exportURL;
    int32_t caretFace;
    NSString *previousInput;
    NSMutableArray<NSArray *> *edits;
    NSPanel *typePanel;
    NSPopUpButton *faces, *presets, *featureMenu, *writingMode;
    NSStackView *axes, *typeControls, *variations;
    NSScrollView *axisScroll;
    NSLayoutConstraint *axisHeight;
    NSTextField *feature, *status;
    NSButton *apply;
    NSMutableArray<NSSlider *> *sliders;
    NSImage *bitmap;
    NSMutableArray<NSValue *> *selection;
    NSRect caret;
    NSPoint pointer;
    int32_t events;
}
@end

static NSString *axisValue(double value) {
    return [NSString stringWithFormat:@"%.5g", value];
}

@implementation OTState

- (void)windowWillClose:(NSNotification *)note { events |= OT_QUIT; }
- (void)windowDidResize:(NSNotification *)note { events |= OT_CHANGED; }
- (void)windowDidChangeBackingProperties:(NSNotification *)note { events |= OT_CHANGED; }
// NSTextStorage reports the post-edit UTF-16 range. Keep the previous string
// so deletion and replacement offsets refer to the exact pre-edit bytes.
- (void)recordEdit:(NSString *)next range:(NSRange)after oldLength:(NSUInteger)length {
    NSUInteger at = after.location;
    // The text view can report unchanged letters around an edit. Leave them out, on scalar boundaries.
    NSUInteger tail = 0, most = MIN(length, after.length);
    while (tail < most && [previousInput characterAtIndex:at + length - tail - 1] == [next characterAtIndex:NSMaxRange(after) - tail - 1]) ++tail;
    if (tail && CFStringIsSurrogateLowCharacter([previousInput characterAtIndex:at + length - tail])) --tail;
    length -= tail; after.length -= tail;
    NSUInteger head = 0;
    most = MIN(length, after.length);
    while (head < most && [previousInput characterAtIndex:at + head] == [next characterAtIndex:at + head]) ++head;
    if (head && CFStringIsSurrogateHighCharacter([previousInput characterAtIndex:at + head - 1])) --head;
    at += head; length -= head;
    after = NSMakeRange(at, after.length - head);
    NSData *prefix = [[previousInput substringToIndex:at] dataUsingEncoding:NSUTF8StringEncoding];
    NSData *removed = [[previousInput substringWithRange:NSMakeRange(at, length)] dataUsingEncoding:NSUTF8StringEncoding];
    NSData *added = [[next substringWithRange:after] dataUsingEncoding:NSUTF8StringEncoding];
    if (!prefix || !removed || !added) return;
    previousInput = [next copy];
    if ([removed isEqualToData:added]) return;
    [samples selectItemAtIndex:0];
    [edits addObject:@[@(prefix.length), @(prefix.length + removed.length), added]];
    events |= OT_TEXT | OT_CHANGED;
}
- (void)storageChanged:(NSNotification *)note {
    NSTextStorage *storage = note.object;
    if (quiet || storage != input.textStorage || !(storage.editedMask & NSTextStorageEditedCharacters)) return;
    NSRange range = storage.editedRange;
    NSInteger removed = (NSInteger)range.length - storage.changeInLength;
    if (range.location == NSNotFound || NSMaxRange(range) > storage.length || removed < 0 ||
        range.location + (NSUInteger)removed > previousInput.length ||
        (NSInteger)previousInput.length + storage.changeInLength != (NSInteger)storage.length) return;
    [self recordEdit:storage.string range:range oldLength:(NSUInteger)removed];
}
- (void)textViewDidChangeSelection:(NSNotification *)note { if (!quiet) events |= OT_SELECT | OT_CHANGED; }
- (void)textDidChange:(NSNotification *)note {
    [input setNeedsDisplay:YES];
    NSString *next = input.string;
    if ([previousInput isEqualToString:next]) return;
    // Some edits send only this notification. Trim the common
    // prefix and suffix, keeping both ends on Unicode scalar boundaries.
    NSUInteger a = 0, b = previousInput.length, c = next.length;
    while (a < b && a < c && [previousInput characterAtIndex:a] == [next characterAtIndex:a]) ++a;
    if (a && a < b && CFStringIsSurrogateLowCharacter([previousInput characterAtIndex:a])) --a;
    while (b > a && c > a && [previousInput characterAtIndex:b-1] == [next characterAtIndex:c-1]) { --b; --c; }
    if (b < previousInput.length && CFStringIsSurrogateLowCharacter([previousInput characterAtIndex:b])) { ++b; ++c; }
    [self recordEdit:next range:NSMakeRange(a, c-a) oldLength:b-a];
}
- (void)pickSample:(NSPopUpButton *)sender {
    NSString *text = sender.selectedItem.representedObject;
    if (!text) return;
    [window makeFirstResponder:preview];
    ruby.state = [text hasPrefix:@"{"] ? NSControlStateValueOn : ruby.state;
    NSData *data = [text dataUsingEncoding:NSUTF8StringEncoding];
    ot_set_input((__bridge OTWindow *)self, data.bytes, (int32_t)data.length);
}
- (void)pressStyle:(NSSegmentedControl *)sender {
    pressed |= 1 << sender.selectedSegment;
    events |= OT_STYLE | OT_CHANGED;
}
- (void)toggleStyle:(NSMenuItem *)sender {
    [styles setSelected:![styles isSelectedForSegment:sender.tag] forSegment:sender.tag];
    pressed |= 1 << sender.tag;
    events |= OT_STYLE | OT_CHANGED;
}
- (void)changeCharacter:(NSControl *)sender {
    if (sender == lineStyle || sender == lineColored) [styles setSelected:YES forSegment:2];
    pressed |= (int32_t)sender.tag;
    events |= OT_STYLE | OT_CHANGED;
}
- (void)pickInk:(NSColorWell *)sender {
    NSButton *own = sender == colors[OT_UNDERLINE_COLOR] ? lineColored : emphasisColored;
    own.state = NSControlStateValueOn;
    [self changeCharacter:own];
}
- (void)clearStyles:(id)sender {
    for (NSInteger i = 0; i < 4; ++i) [styles setSelected:NO forSegment:i];
    for (NSPopUpButton *menu in @[lineStyle, raise, emphasis, digits]) [menu selectItemAtIndex:0];
    for (NSButton *box2 in @[lineColored, emphasisOpen, emphasisColored, combine]) box2.state = NSControlStateValueOff;
    pressed = OT_STYLE_BITS;
    events |= OT_STYLE | OT_CHANGED;
}
- (void)controlTextDidChange:(NSNotification *)note {
    if (note.object == tabStops) [self readStops];
    events |= OT_CHANGED;
}
- (void)readStops {
    [stops removeAllObjects];
    BOOL good = YES;
    double last = 0;
    NSCharacterSet *between = [NSCharacterSet characterSetWithCharactersInString:@", ;"];
    for (NSString *part in [tabStops.stringValue componentsSeparatedByCharactersInSet:between]) {
        if (!part.length) continue;
        NSScanner *scanner = [NSScanner scannerWithString:part];
        double at = 0;
        if (![scanner scanDouble:&at] || !scanner.atEnd || !(at > last) || at > 10000 || stops.count == 64) { good = NO; break; }
        last = at;
        [stops addObject:@(at)];
    }
    if (!good) [stops removeAllObjects];
    tabStops.textColor = good ? NSColor.controlTextColor : NSColor.systemRedColor;
}
- (void)chooseFile:(NSString *)message types:(NSArray<UTType *> *)types kind:(int)kind {
    if (window.attachedSheet) return;
    NSOpenPanel *panel = [NSOpenPanel openPanel];
    panel.message = message;
    if (types) panel.allowedContentTypes = types;
    [panel beginSheetModalForWindow:window completionHandler:^(NSModalResponse response) {
        if (response == NSModalResponseOK) [self queueFonts:@[panel.URL.path] kind:kind];
    }];
}
- (void)insertImage:(id)sender { [self chooseFile:@"Choose a PNG image to put in the text." types:@[UTTypePNG] kind:3]; }
- (void)pickHyphens:(NSPopUpButton *)sender {
    if (sender.indexOfSelectedItem == sender.numberOfItems - 1) {
        [sender selectItemAtIndex:sender.numberOfItems - 2];
        [self chooseFile:@"Choose hyphenation patterns from the TeX project, or a list of patterns." types:nil kind:2];
    }
    events |= OT_CHANGED;
}
- (void)showCharacters:(id)sender { [self showPanel:charactersPanel]; }
- (void)showShape:(id)sender { [self showPanel:shapePanel]; }
- (void)resetShape:(id)sender {
    [shape selectItemAtIndex:0];
    effects[OT_ROTATE].doubleValue = 0;
    effects[OT_PATH_SIZE].doubleValue = 400;
    [self moveEffect:effects[OT_ROTATE]];
    [self moveEffect:effects[OT_PATH_SIZE]];
}
- (void)stepSize:(NSMenuItem *)sender {
    size.doubleValue = round(size.doubleValue) + sender.tag;
    [self change:size];
}
- (void)editLanguage:(id)sender {
    if ([language.stringValue isEqual:shownLanguage ?: @""]) return;
    shownLanguage = language.stringValue;
    languageEdited = YES;
    events |= OT_CHANGED;
}
- (void)queueFonts:(NSArray<NSString *> *)names kind:(int)kind {
    for (NSString *name in names) [addedFiles addObject:@[@(kind), name]];
    events |= OT_FILES | OT_CHANGED;
}
- (void)openFonts:(id)sender {
    if (window.attachedSheet) return;
    NSOpenPanel *panel = [NSOpenPanel openPanel];
    panel.allowsMultipleSelection = YES;
    panel.message = @"Choose TrueType, OpenType, WOFF or WOFF2 fonts.";
    panel.prompt = @"Add";
    NSMutableArray *types = [NSMutableArray arrayWithObject:UTTypeFont];
    for (NSString *extension in @[@"ttf", @"otf", @"ttc", @"otc", @"woff", @"woff2"]) {
        UTType *type = [UTType typeWithFilenameExtension:extension];
        if (type) [types addObject:type];
    }
    panel.allowedContentTypes = types;
    [panel beginSheetModalForWindow:window completionHandler:^(NSModalResponse response) {
        if (response == NSModalResponseOK) [self addFiles:panel.URLs];
    }];
}
- (void)addFiles:(NSArray<NSURL *> *)urls { [self queueFonts:[urls valueForKey:@"path"] kind:0]; }
- (void)addFamily:(NSMenuItem *)sender { [self queueFonts:@[sender.title] kind:1]; }
- (void)menuNeedsUpdate:(NSMenu *)menu {
    if (menu.numberOfItems) return;
    for (NSString *family in NSFontManager.sharedFontManager.availableFontFamilies)
        if (![family hasPrefix:@"."]) [menu addItemWithTitle:family action:@selector(addFamily:) keyEquivalent:@""].target = self;
}
- (NSArray<NSURL *> *)droppedFonts:(id<NSDraggingInfo>)info {
    NSArray *urls = [info.draggingPasteboard readObjectsForClasses:@[NSURL.class] options:@{NSPasteboardURLReadingFileURLsOnlyKey: @YES}];
    NSSet *kinds = [NSSet setWithArray:@[@"ttf", @"otf", @"ttc", @"otc", @"woff", @"woff2"]];
    return [urls filteredArrayUsingPredicate:[NSPredicate predicateWithBlock:^BOOL(NSURL *url, NSDictionary *bindings) {
        return [kinds containsObject:url.pathExtension.lowercaseString];
    }]];
}
- (NSDragOperation)draggingEntered:(id<NSDraggingInfo>)info { return [self droppedFonts:info].count ? NSDragOperationCopy : NSDragOperationNone; }
- (BOOL)performDragOperation:(id<NSDraggingInfo>)info {
    NSArray *urls = [self droppedFonts:info];
    if (urls.count) [self addFiles:urls];
    return urls.count > 0;
}
- (void)showPanel:(NSPanel *)panel {
    if (!panel.isVisible) {
        NSRect frame = window.frame;
        CGFloat x = NSMaxX(frame) + 8, y = NSMaxY(frame) - 32;
        if (x + NSWidth(panel.frame) > NSMaxX(window.screen.visibleFrame))
            x = NSMaxX(frame) - NSWidth(panel.frame) - 8;
        for (NSPanel *other in @[typePanel, charactersPanel, paragraphPanel, shapePanel, effectsPanel])
            if (other != panel && other.isVisible) y = MIN(y, NSMinY(other.frame) - 8);
        if (y - NSHeight(panel.frame) < NSMinY(window.screen.visibleFrame)) { x -= 36; y = NSMaxY(frame) - 68; }
        [panel setFrameTopLeftPoint:NSMakePoint(x, y)];
        [window addChildWindow:panel ordered:NSWindowAbove];
    }
    [panel makeKeyAndOrderFront:nil];
}
- (void)showParagraph:(id)sender { [self showPanel:paragraphPanel]; }
- (void)showEffects:(id)sender { [self showPanel:effectsPanel]; }
- (void)moveSpacing:(OTAxisSlider *)sender {
    sender.doubleValue = round(sender.doubleValue * 2) / 2;
    sender.readout.stringValue = sender.tag == 5 && sender.doubleValue == 0 ? @"Auto" : [NSString stringWithFormat:@"%.1f px", sender.doubleValue];
    events |= OT_CHANGED;
}
- (void)moveHighlight:(OTAxisSlider *)sender {
    sender.doubleValue = round(sender.doubleValue);
    [self changeEffects:sender];
    sender.readout.stringValue = sender.doubleValue > 0 ? [NSString stringWithFormat:@"%.0f%%", sender.doubleValue] : @"Off";
    events |= OT_CHANGED;
}
- (void)resetParagraph:(id)sender {
    tabStops.stringValue = @"";
    [self readStops];
    [overflow selectItemAtIndex:0];
    [hyphens selectItemAtIndex:0];
    for (OTAxisSlider *slider in spacing) { slider.doubleValue = 0; [self moveSpacing:slider]; }
    [lineLimit selectItemAtIndex:0];
    [lineBreaks selectItemAtIndex:0];
    [punctuation selectItemAtIndex:0];
    [direction2 selectItemAtIndex:0];
    autospace.state = NSControlStateValueOff;
    ruby.state = NSControlStateValueOff;
    if (palette.numberOfItems) [palette selectItemAtIndex:0];
    events |= OT_CHANGED;
}
- (void)moveEffect:(OTAxisSlider *)sender {
    NSInteger which = sender.tag;
    BOOL half = which == OT_OUTLINE;
    double value = sender.doubleValue = half ? round(sender.doubleValue * 2) / 2 : round(sender.doubleValue);
    BOOL off = value == 0 && (half || which == OT_SHADOW || which == OT_GLOW || which == OT_BLUR);
    sender.readout.stringValue = which == OT_IMAGE_HEIGHT && value == 0 ? @"As text" : off ? @"Off" : [NSString stringWithFormat:which == OT_ANGLE || which == OT_ROTATE ? @"%.0f°" : half ? @"%.1f px" : @"%.0f px", value];
    [self changeEffects:sender];
}
- (void)changeEffects:(id)sender {
    colors[OT_FILL_COLOR].enabled = fill.indexOfSelectedItem > 0;
    colors[OT_SECOND_COLOR].enabled = effects[OT_ANGLE].enabled = fill.indexOfSelectedItem >= 2;
    colors[OT_MIDDLE_COLOR].hidden = fill.indexOfSelectedItem != 3;
    highlightMode.enabled = highlight.doubleValue > 0;
    colors[OT_HIGHLIGHT_COLOR].enabled = highlight.doubleValue > 0 && highlightMode.indexOfSelectedItem < 2;
    effects[OT_PATH_SIZE].enabled = shape.indexOfSelectedItem > 0 && shape.indexOfSelectedItem < 4;
    pathField.enabled = shape.indexOfSelectedItem == 4;
    if (!pathField.enabled) pathNote.hidden = YES;
    colors[OT_BOX_COLOR].enabled = effects[OT_PADDING].enabled = effects[OT_RADIUS].enabled = box.indexOfSelectedItem > 0;
    events |= OT_CHANGED;
}
- (void)resetEffects:(id)sender {
    const double values[OT_EFFECT_COUNT] = {[OT_ANGLE] = 90, [OT_SHADOW_BLUR] = 4, [OT_PADDING] = 12, [OT_RADIUS] = 8};
    const NSInteger count = OT_ROTATE;
    const uint32_t inks[OT_COLOR_COUNT] = {0xffc23cff, 0xff4060ff, 0x2060c0ff, 0x000000a0, 0x40a0ffff, 0x4080ff50,
        [OT_MIDDLE_COLOR] = 0xff8a30ff, [OT_HIGHLIGHT_COLOR] = 0xf08214ff, [OT_UNDERLINE_COLOR] = 0xd03030ff, [OT_EMPHASIS_COLOR] = 0xd03030ff};
    [fill selectItemAtIndex:0];
    [box selectItemAtIndex:0];
    [highlightMode selectItemAtIndex:0];
    for (NSUInteger i = 0; i < OT_COLOR_COUNT; ++i)
        colors[i].color = [NSColor colorWithSRGBRed:(inks[i] >> 24) / 255.0 green:(inks[i] >> 16 & 255) / 255.0
            blue:(inks[i] >> 8 & 255) / 255.0 alpha:(inks[i] & 255) / 255.0];
    highlight.doubleValue = 0; [self moveHighlight:highlight];
    for (NSInteger i = 0; i < count; ++i) { effects[i].doubleValue = values[i]; [self moveEffect:effects[i]]; }
}
- (void)pickFormat:(NSPopUpButton *)sender {
    savePanel.allowedContentTypes = @[@[UTTypePNG, UTTypeSVG, UTTypePDF][(NSUInteger)sender.indexOfSelectedItem]];
}
- (void)showExport:(id)sender {
    if (window.attachedSheet) return;
    savePanel = [NSSavePanel savePanel];
    savePanel.title = @"Export";
    savePanel.prompt = @"Export";
    savePanel.nameFieldStringValue = @"Text";
    NSPopUpButton *format = [[NSPopUpButton alloc] initWithFrame:NSZeroRect pullsDown:NO];
    [format addItemsWithTitles:@[@"PNG image", @"SVG drawing", @"PDF document"]];
    format.target = self;
    format.action = @selector(pickFormat:);
    [format setAccessibilityLabel:@"File format"];
    [self pickFormat:format];
    NSStackView *accessory = [NSStackView stackViewWithViews:@[[NSTextField labelWithString:@"Format"], format]];
    accessory.edgeInsets = NSEdgeInsetsMake(12, 20, 12, 20);
    savePanel.accessoryView = accessory;
    [savePanel beginSheetModalForWindow:window completionHandler:^(NSModalResponse response) {
        if (response == NSModalResponseOK) [self exportTo:self->savePanel.URL];
        self->savePanel = nil;
    }];
}
- (void)exportTo:(NSURL *)url { exportURL = url; events |= OT_EXPORT; }
- (void)showType:(id)sender {
    if (!typePanel.isVisible) {
        if (caretFace >= 0 && caretFace != faces.indexOfSelectedItem) {
            [faces selectItemAtIndex:caretFace];
            [self pickFace:faces];
        }
    }
    [self showPanel:typePanel];
}
- (void)pickFace:(id)sender { events |= OT_FACE | OT_CHANGED; }
- (void)preferFace:(NSPopUpButton *)sender {
    [faces selectItemAtIndex:sender.indexOfSelectedItem];
    [self pickFace:sender];
}
- (void)pickPreset:(id)sender { events |= OT_PRESET | OT_CHANGED; }
- (void)moveAxis:(OTAxisSlider *)sender {
    sender.readout.stringValue = axisValue(sender.doubleValue);
    [presets selectItemAtIndex:0];
    events |= OT_AXES | OT_CHANGED;
}
- (void)setFeature:(id)sender { events |= OT_FEATURE | OT_CHANGED; }
- (void)pickFeature:(NSPopUpButton *)sender {
    NSString *tag = sender.selectedItem.representedObject;
    if (tag) {
        feature.stringValue = [tag stringByAppendingString:@"=1"];
        status.stringValue = @"Use 1 to turn a feature on or 0 to turn it off.";
    }
    [sender selectItemAtIndex:0];
}
- (void)change:(id)sender {
    sizeValue.stringValue = [NSString stringWithFormat:@"%.0f px", round(size.doubleValue)];
    events |= OT_CHANGED;
}
@end
static void drawOrigins(NSArray<NSDictionary *> *glyphs, NSRect bounds) {
    NSDictionary *style = @{NSFontAttributeName: [NSFont monospacedDigitSystemFontOfSize:10 weight:NSFontWeightRegular],
                            NSForegroundColorAttributeName: NSColor.secondaryLabelColor};
    NSMutableArray<NSValue *> *taken = [NSMutableArray new];
    for (NSDictionary *item in glyphs) {
        NSPoint at = [item[@"at"] pointValue];
        [[NSColor.systemOrangeColor colorWithAlphaComponent:0.9] setFill];
        [[NSBezierPath bezierPathWithOvalInRect:NSMakeRect(at.x - 2, at.y - 2, 4, 4)] fill];
        NSSize size = [item[@"label"] sizeWithAttributes:style];
        for (int line = 0; line < 4; ++line) {
            NSRect box = NSMakeRect(at.x + 2, at.y - 6 - (line + 1) * size.height, size.width, size.height);
            BOOL clear = NSContainsRect(bounds, box);
            for (NSValue *other in taken) if (NSIntersectsRect(NSInsetRect(box, -3, 0), other.rectValue)) clear = NO;
            if (!clear) continue;
            [taken addObject:[NSValue valueWithRect:box]];
            [[NSColor.textBackgroundColor colorWithAlphaComponent:0.75] setFill];
            NSRectFillUsingOperation(box, NSCompositingOperationSourceOver);
            [item[@"label"] drawAtPoint:box.origin withAttributes:style];
            break;
        }
    }
}
@implementation OTView
- (void)drawRect:(NSRect)rect {
    NSBezierPath *paper = [NSBezierPath bezierPathWithRoundedRect:NSInsetRect(self.bounds, 0.5, 0.5)
                                                        xRadius:9 yRadius:9];
    [NSColor.textBackgroundColor setFill];
    [paper fill];
    [NSColor.separatorColor setStroke];
    [paper stroke];
    [paper addClip];
    OTState *s = self.owner;
    if (!s) return;
    CGImageRef image = [s->bitmap CGImageForProposedRect:NULL context:nil hints:nil];
    if (image) {
        CGContextRef context = NSGraphicsContext.currentContext.CGContext;
        // Text fitted to the pixel grid has one pixel per point. Show those pixels as they are.
        if (s->hinting.indexOfSelectedItem > 0) CGContextSetInterpolationQuality(context, kCGInterpolationNone);
        CGContextDrawImage(context, self.bounds, image);
    }
    if (!s->input.string.length || (s->shape.indexOfSelectedItem > 0 && !ot_writing_mode((__bridge OTWindow *)s))) return;
    [NSGraphicsContext.currentContext saveGraphicsState];
    NSAffineTransform *turn = [NSAffineTransform transform];
    [turn translateXBy:NSMidX(self.bounds) yBy:NSMidY(self.bounds)];
    [turn rotateByDegrees:-s->effects[OT_ROTATE].doubleValue];
    [turn translateXBy:-NSMidX(self.bounds) yBy:-NSMidY(self.bounds)];
    [turn concat];
    [self drawMarks:s];
    [NSGraphicsContext.currentContext restoreGraphicsState];
}
- (void)drawMarks:(OTState *)s {
    if (s->origins.state == NSControlStateValueOn) drawOrigins(s->glyphs, self.bounds);
    if (s->overlays.state != NSControlStateValueOn) return;
    [[NSColor.controlAccentColor colorWithAlphaComponent:0.22] setFill];
    for (NSValue *v in s->selection) NSRectFillUsingOperation(v.rectValue,NSCompositingOperationSourceOver);
    [NSColor.controlAccentColor setFill]; NSRectFill(s->caret);
}
- (void)viewDidChangeEffectiveAppearance {
    [super viewDidChangeEffectiveAppearance];
    if (self.owner) self.owner->events |= OT_CHANGED;
}
- (void)resetCursorRects { [self addCursorRect:self.bounds cursor:NSCursor.IBeamCursor]; }
- (BOOL)acceptsFirstResponder { return YES; }
- (void)mouseDown:(NSEvent *)e { OTState *s=self.owner; [self.window makeFirstResponder:self]; s->pointer=[self convertPoint:e.locationInWindow fromView:nil]; s->events|=OT_CLICK; }
- (void)mouseDragged:(NSEvent *)e { OTState *s=self.owner; s->pointer=[self convertPoint:e.locationInWindow fromView:nil]; s->events|=OT_DRAG; }
- (void)keyDown:(NSEvent *)event {
    NSString *characters = event.charactersIgnoringModifiers;
    unichar key = characters.length == 1 ? [characters characterAtIndex:0] : 0;
    OTState *s = self.owner;
    BOOL shift = (event.modifierFlags & NSEventModifierFlagShift) != 0;
    if (shift && (key == NSLeftArrowFunctionKey || key == NSRightArrowFunctionKey || key == NSUpArrowFunctionKey || key == NSDownArrowFunctionKey))
        s->events |= OT_EXTEND;
    if (key == NSLeftArrowFunctionKey) s->events |= OT_LEFT;
    else if (key == NSRightArrowFunctionKey) s->events |= OT_RIGHT;
    else if (key == NSUpArrowFunctionKey) s->events |= OT_UP;
    else if (key == NSDownArrowFunctionKey) s->events |= OT_DOWN;
    else if (s->ruby.state != NSControlStateValueOn && !(event.modifierFlags & NSEventModifierFlagCommand) && characters.length) {
        [self.window makeFirstResponder:s->input];
        [s->input keyDown:event];
    } else [super keyDown:event];
}
- (void)scrollWheel:(NSEvent *)event {
    OTState *s = self.owner;
    CGFloat step = event.hasPreciseScrollingDeltas ? 1 : 12;
    int32_t mode = ot_writing_mode((__bridge OTWindow *)s);
    // Later columns are on the left in the first vertical mode, and on the right in the second.
    CGFloat across = fabs(event.scrollingDeltaX) > fabs(event.scrollingDeltaY) ? event.scrollingDeltaX * (mode == 1 ? -1 : 1) : event.scrollingDeltaY;
    s->scroll -= (mode ? across : event.scrollingDeltaY) * step;
    s->events |= OT_CHANGED;
}

@end

static NSTextField *heading(NSString *title) {
    NSTextField *field = [NSTextField labelWithString:title];
    field.font = [NSFont systemFontOfSize:15 weight:NSFontWeightSemibold];
    return field;
}
static NSTextField *caption(NSString *text) {
    NSTextField *field = [NSTextField labelWithString:text];
    field.font = [NSFont systemFontOfSize:12];
    field.textColor = NSColor.secondaryLabelColor;
    return field;
}
static void flexible(NSView *view) {
    [view setContentHuggingPriority:NSLayoutPriorityDefaultLow - 1 forOrientation:NSLayoutConstraintOrientationHorizontal];
    [view setContentCompressionResistancePriority:NSLayoutPriorityDefaultLow forOrientation:NSLayoutConstraintOrientationHorizontal];
}
static NSStackView *row(NSArray<NSView *> *views) {
    NSStackView *stack = [NSStackView stackViewWithViews:views];
    stack.alignment = NSLayoutAttributeCenterY;
    stack.spacing = 10;
    return stack;
}
static NSStackView *column(NSArray<NSView *> *views, CGFloat spacing) {
    NSStackView *stack = [NSStackView stackViewWithViews:views];
    stack.orientation = NSUserInterfaceLayoutOrientationVertical;
    stack.alignment = NSLayoutAttributeLeading;
    stack.spacing = spacing;
    for (NSView *view in views) [view.widthAnchor constraintEqualToAnchor:stack.widthAnchor].active = YES;
    return stack;
}
static NSBox *separator(void) {
    NSBox *box = [NSBox new];
    box.boxType = NSBoxSeparator;
    return box;
}
static NSPopUpButton *popup(OTState *s, SEL action, NSString *label) {
    NSPopUpButton *button = [[NSPopUpButton alloc] initWithFrame:NSZeroRect pullsDown:NO];
    button.target = s;
    button.action = action;
    [button setAccessibilityLabel:label];
    [button.cell setLineBreakMode:NSLineBreakByTruncatingTail];
    flexible(button);
    return button;
}
static NSSegmentedControl *segments(OTState *s, SEL action, NSSegmentSwitchTracking tracking, NSString *label,
    NSArray<NSString *> *symbols, NSArray<NSString *> *names) {
    NSSegmentedControl *control = [NSSegmentedControl new];
    control.segmentCount = (NSInteger)symbols.count;
    control.trackingMode = tracking;
    control.target = s;
    control.action = action;
    [control setAccessibilityLabel:label];
    for (NSUInteger i = 0; i < symbols.count; ++i) {
        if (symbols[i].length) [control setImage:[NSImage imageWithSystemSymbolName:symbols[i] accessibilityDescription:names[i]] forSegment:(NSInteger)i];
        [control setToolTip:names[i] forSegment:(NSInteger)i];
    }
    return control;
}
static NSStackView *detail(NSTextField *label, NSTextField *value) {
    value.alignment = NSTextAlignmentRight;
    value.lineBreakMode = NSLineBreakByTruncatingTail;
    flexible(value);
    return row(@[label, value]);
}

static NSStackView *makeWorkspace(OTState *s) {
    s->samples = popup(s, @selector(pickSample:), @"Text sample");
    s->samples.autoenablesItems = NO;
    [s->samples addItemWithTitle:@"Custom text"];
    s->samples.lastItem.enabled = NO;
    [s->samples.widthAnchor constraintEqualToConstant:174].active = YES;
    NSStackView *source = row(@[heading(@"Text"), [NSView new], caption(@"Sample"), s->samples]);

    NSScrollView *field = [NSScrollView new];
    field.borderType = NSBezelBorder;
    field.hasVerticalScroller = YES;
    field.autohidesScrollers = YES;
    [field.heightAnchor constraintEqualToConstant:84].active = YES;
    s->input = [[OTEditor alloc] initWithFrame:NSMakeRect(0, 0, 400, 80)];
    s->input.richText = NO;
    s->input.font = [NSFont systemFontOfSize:17];
    s->input.textContainerInset = NSMakeSize(4, 6);
    s->input.allowsUndo = YES;
    s->input.autoresizingMask = NSViewWidthSizable;
    s->input.verticallyResizable = YES;
    s->input.maxSize = NSMakeSize(CGFLOAT_MAX, CGFLOAT_MAX);
    s->input.automaticQuoteSubstitutionEnabled = NO;
    s->input.automaticDashSubstitutionEnabled = NO;
    s->input.automaticTextReplacementEnabled = NO;
    s->input.automaticSpellingCorrectionEnabled = NO;
    [s->input setAccessibilityLabel:@"Text to preview"];
    s->input.delegate = s;
    field.documentView = s->input;
    s->previousInput = @"";
    s->edits = [NSMutableArray new];
    [NSNotificationCenter.defaultCenter addObserver:s selector:@selector(storageChanged:)
        name:NSTextStorageDidProcessEditingNotification object:nil];

    s->summary = caption(@"");
    s->summary.toolTip = @"Line and glyph counts for the whole text, followed by the renderer.";
    NSStackView *header = row(@[heading(@"Preview"), [NSView new], s->summary]);
    s->preview = [OTView new];
    s->preview.owner = s;
    [s->preview setAccessibilityElement:YES];
    [s->preview setAccessibilityRole:NSAccessibilityImageRole];
    [s->preview setAccessibilityLabel:@"Rendered text"];
    [s->preview setAccessibilityHelp:@"Click to inspect a letter, drag to select, use the arrow keys, or type to change the text."];
    s->hint = caption(@"");
    s->hint.lineBreakMode = NSLineBreakByTruncatingTail;
    flexible(s->hint);
    NSStackView *workspace = column(@[source, field, header, s->preview, s->hint], 10);
    [workspace setCustomSpacing:22 afterView:field];
    return workspace;
}

static NSStackView *makeSidebar(OTState *s) {
    s->preferred = popup(s, @selector(preferFace:), @"Preferred font");
    s->preferred.toolTip = @"Try this font first. Other loaded fonts fill in missing characters.";
    s->addFont = [[NSPopUpButton alloc] initWithFrame:NSZeroRect pullsDown:YES];
    s->addFont.controlSize = NSControlSizeSmall;
    s->addFont.font = [NSFont systemFontOfSize:NSFont.smallSystemFontSize];
    s->addFont.bordered = NO;
    s->addFont.toolTip = @"Add font files or installed fonts. You can also drop font files on the window.";
    [s->addFont setAccessibilityLabel:@"Add a font"];
    [s->addFont addItemWithTitle:@"Add"];
    [s->addFont.menu addItemWithTitle:@"Font Files…" action:@selector(openFonts:) keyEquivalent:@""].target = s;
    NSMenu *installed = [[NSMenu alloc] initWithTitle:@"Installed Fonts"];
    installed.delegate = s;
    [s->addFont.menu addItemWithTitle:@"Installed Fonts" action:nil keyEquivalent:@""].submenu = installed;
    s->addedFiles = [NSMutableArray new];
    NSStackView *font = column(@[row(@[[NSTextField labelWithString:@"Preferred font"], [NSView new], s->addFont]), s->preferred], 7);
    s->sizeValue = [NSTextField labelWithString:@""];
    s->sizeValue.font = [NSFont monospacedDigitSystemFontOfSize:13 weight:NSFontWeightMedium];
    s->size = [NSSlider sliderWithValue:72 minValue:20 maxValue:160 target:s action:@selector(change:)];
    s->size.continuous = YES;
    [s->size setAccessibilityLabel:@"Font size in pixels"];
    NSStackView *sizing = column(@[detail([NSTextField labelWithString:@"Font size"], s->sizeValue), s->size], 5);
    s->writingMode = popup(s, @selector(change:), @"Writing mode");
    [s->writingMode addItemsWithTitles:@[@"Horizontal", @"Vertical, right to left", @"Vertical, left to right"]];
    NSStackView *writing = column(@[[NSTextField labelWithString:@"Writing mode"], s->writingMode], 7);
    s->justify = popup(s, @selector(change:), @"Justification");
    [s->justify addItemsWithTitles:@[@"None", @"Arabic only", @"Full"]];
    s->justify.toolTip = @"Arabic only lengthens horizontal Arabic lines within limits. Full stretches every wrapped line to the edge.";
    NSStackView *justification = row(@[[NSTextField labelWithString:@"Justify"], s->justify]);
    s->styles = segments(s, @selector(pressStyle:), NSSegmentSwitchTrackingSelectAny, @"Style",
        @[@"bold", @"italic", @"underline", @"strikethrough"], @[@"Bold", @"Italic", @"Underline", @"Strikethrough"]);
    for (NSInteger i = 0; i < 4; ++i)
        [s->styles setToolTip:[[s->styles toolTipForSegment:i] stringByAppendingString:@" the selection, or all of the text"] forSegment:i];
    s->alignment = segments(s, @selector(change:), NSSegmentSwitchTrackingSelectOne, @"Alignment",
        @[@"", @"text.alignleft", @"text.aligncenter", @"text.alignright"], @[@"Center one line, and start longer text at the edge", @"Left", @"Center", @"Right"]);
    [s->alignment setLabel:@"Auto" forSegment:0];
    s->alignment.selectedSegment = 0;
    NSStackView *styling = row(@[[NSTextField labelWithString:@"Style"], [NSView new], s->styles]);
    NSStackView *aligning = row(@[[NSTextField labelWithString:@"Align"], [NSView new], s->alignment]);
    s->overlays = [NSButton checkboxWithTitle:@"Show caret and selection" target:s action:@selector(change:)];
    s->overlays.state = NSControlStateValueOn;
    s->origins = [NSButton checkboxWithTitle:@"Show glyph origins and bytes" target:s action:@selector(change:)];
    s->origins.toolTip = @"Mark where each glyph is drawn, with its number in the font and the UTF-8 bytes it stands for.";
    [s change:nil];

    s->fallback = caption(@"");
    s->fallback.toolTip = @"The preferred font doesn't cover this text, so another loaded font is used.";
    NSStackView *context = row(@[heading(@"At the caret"), [NSView new], s->fallback]);
    s->fontName = [NSTextField labelWithString:@"—"];
    s->fontName.lineBreakMode = NSLineBreakByTruncatingTail;
    s->fontName.font = [NSFont systemFontOfSize:13 weight:NSFontWeightMedium];
    flexible(s->fontName);
    s->scriptName = [NSTextField labelWithString:@"—"];
    s->direction = [NSTextField labelWithString:@"—"];
    s->position = [NSTextField labelWithString:@"—"];
    s->positionLabel = caption(@"UTF-8 offset");
    s->position.toolTip = @"Byte position in the original text. A selection shows the start and end offsets.";
    NSStackView *details = column(@[s->fontName, detail(caption(@"Script"), s->scriptName),
        detail(caption(@"Direction"), s->direction), detail(s->positionLabel, s->position)], 10);
    NSButton *typography = [NSButton buttonWithTitle:@"Typography…" target:s action:@selector(showType:)];
    typography.toolTip = @"Edit font variations and OpenType features.";
    NSButton *paragraph = [NSButton buttonWithTitle:@"Paragraph…" target:s action:@selector(showParagraph:)];
    paragraph.toolTip = @"Edit spacing, the line limit and the color palette.";
    NSButton *effects = [NSButton buttonWithTitle:@"Effects…" target:s action:@selector(showEffects:)];
    effects.toolTip = @"Color the text and add an outline, shadow, glow or box.";
    NSButton *export = [NSButton buttonWithTitle:@"Export…" target:s action:@selector(showExport:)];
    export.toolTip = @"Save the text as a PNG, SVG or PDF file.";
    NSButton *characters = [NSButton buttonWithTitle:@"Characters…" target:s action:@selector(showCharacters:)];
    characters.toolTip = @"Underline styles, superscripts, emphasis marks, upright digits and images.";
    NSButton *shape = [NSButton buttonWithTitle:@"Shape…" target:s action:@selector(showShape:)];
    shape.toolTip = @"Set the text along a curve, or turn it.";
    NSStackView *first = row(@[typography, characters]), *second = row(@[paragraph, shape]), *third = row(@[effects, export]);
    first.distribution = second.distribution = third.distribution = NSStackViewDistributionFillEqually;
    NSStackView *panels = column(@[first, second, third], 8);
    NSBox *rule = separator();
    NSStackView *sidebar = column(@[heading(@"Layout"), font, styling, sizing, writing, aligning, justification, s->overlays, s->origins,
        rule, context, details, panels], 16);
    [sidebar setCustomSpacing:10 afterView:aligning];
    [sidebar setCustomSpacing:10 afterView:font];
    [sidebar setCustomSpacing:10 afterView:justification];
    [sidebar setCustomSpacing:8 afterView:s->overlays];
    [sidebar setCustomSpacing:22 afterView:s->origins];
    [sidebar setCustomSpacing:20 afterView:rule];
    return sidebar;
}

static void makeTypePanel(OTState *s) {
    s->typePanel = [[NSPanel alloc] initWithContentRect:NSMakeRect(0, 0, 380, 300)
        styleMask:NSWindowStyleMaskTitled | NSWindowStyleMaskClosable backing:NSBackingStoreBuffered defer:NO];
    s->typePanel.title = @"Typography";
    s->typePanel.releasedWhenClosed = NO;
    s->faces = popup(s, @selector(pickFace:), @"Font to edit");
    s->faces.toolTip = @"Choose a font to edit. This keeps the original fallback order.";
    s->presets = popup(s, @selector(pickPreset:), @"Variation preset");
    s->sliders = [NSMutableArray new];
    s->axisScroll = [NSScrollView new];
    s->axisScroll.drawsBackground = NO;
    s->axisScroll.hasVerticalScroller = YES;
    s->axisScroll.autohidesScrollers = YES;
    s->axisHeight = [s->axisScroll.heightAnchor constraintEqualToConstant:28];
    s->axisHeight.active = YES;
    s->axes = [NSStackView stackViewWithViews:@[]];
    s->axes.orientation = NSUserInterfaceLayoutOrientationVertical;
    s->axes.alignment = NSLayoutAttributeLeading;
    s->axisScroll.documentView = s->axes;
    s->variations = column(@[heading(@"Variations"), s->presets, s->axisScroll], 10);
    s->featureMenu = popup(s, @selector(pickFeature:), @"Available OpenType features");
    s->featureMenu.autoenablesItems = NO;
    s->feature = [NSTextField textFieldWithString:@""];
    s->feature.placeholderString = @"e.g. liga=1";
    [s->feature setAccessibilityLabel:@"Feature tag and value"];
    flexible(s->feature);
    s->feature.target = s;
    s->feature.action = @selector(setFeature:);
    s->apply = [NSButton buttonWithTitle:@"Apply to all" target:s action:@selector(setFeature:)];
    s->status = [NSTextField wrappingLabelWithString:@"Use 1 to turn a feature on or 0 to turn it off."];
    s->status.textColor = NSColor.secondaryLabelColor;
    s->status.font = [NSFont systemFontOfSize:12];
    s->status.preferredMaxLayoutWidth = 340;
    [s->status.heightAnchor constraintEqualToConstant:34].active = YES;
    s->language = [NSComboBox new];
    [s->language addItemsWithObjectValues:@[@"bg", @"he", @"ja", @"ko", @"mk", @"mr", @"ota", @"sr", @"tr", @"zh-Hans", @"zh-Hant"]];
    s->language.placeholderString = @"e.g. sr or zh-Hant";
    s->language.toolTip = @"Chooses regional letter forms and fonts for the language.";
    s->language.target = s;
    s->language.action = @selector(editLanguage:);
    [s->language setAccessibilityLabel:@"Language of the text"];
    s->hinting = popup(s, @selector(change:), @"Fit to pixels");
    [s->hinting addItemsWithTitles:@[@"Off", @"Horizontal strokes", @"Both directions"]];
    s->hinting.toolTip = @"Use the instructions in TrueType fonts. The preview then shows one pixel per point, as on a standard screen.";
    NSTextField *tongue = [NSTextField labelWithString:@"Language"], *fit = [NSTextField labelWithString:@"Fit to pixels"];
    for (NSView *name in @[tongue, fit]) [name.widthAnchor constraintEqualToConstant:84].active = YES;
    s->gpuShaping = [NSButton checkboxWithTitle:@"Shape on the GPU where possible" target:s action:@selector(change:)];
    s->gpuShaping.toolTip = @"The result is the same. Fonts and scripts that the GPU can't shape use the CPU.";
    s->typeControls = column(@[row(@[tongue, s->language]), row(@[fit, s->hinting]), s->gpuShaping, separator(), heading(@"Font to edit"), s->faces, s->variations, separator(),
        heading(@"OpenType features"), s->featureMenu, row(@[s->feature, s->apply]), s->status], 12);
    s->typeControls.translatesAutoresizingMaskIntoConstraints = NO;
    NSView *panel = s->typePanel.contentView;
    [panel addSubview:s->typeControls];
    [NSLayoutConstraint activateConstraints:@[
        [s->typeControls.topAnchor constraintEqualToAnchor:panel.topAnchor constant:18],
        [s->typeControls.leadingAnchor constraintEqualToAnchor:panel.leadingAnchor constant:20],
        [s->typeControls.widthAnchor constraintEqualToConstant:340]
    ]];
}

static void makeParagraphPanel(OTState *s) {
    s->paragraphPanel = [[NSPanel alloc] initWithContentRect:NSMakeRect(0, 0, 380, 240)
        styleMask:NSWindowStyleMaskTitled | NSWindowStyleMaskClosable backing:NSBackingStoreBuffered defer:NO];
    s->paragraphPanel.title = @"Paragraph";
    s->paragraphPanel.releasedWhenClosed = NO;
    s->spacing = [NSMutableArray new];
    NSMutableArray<NSView *> *rows = [NSMutableArray arrayWithObject:heading(@"Spacing")];
    NSArray *controls = @[@[@"Letters", @-5, @20], @[@"Words", @-10, @40], @[@"Lines", @-40, @60],
        @[@"Paragraphs", @0, @80], @[@"First line", @-120, @120], @[@"Tab stops", @0, @240]];
    for (NSArray *control in controls) {
        NSTextField *label = [NSTextField labelWithString:control[0]];
        [label.widthAnchor constraintEqualToConstant:76].active = YES;
        OTAxisSlider *slider = [OTAxisSlider sliderWithValue:0 minValue:[control[1] doubleValue]
            maxValue:[control[2] doubleValue] target:s action:@selector(moveSpacing:)];
        slider.readout = [NSTextField labelWithString:@"0.0 px"];
        slider.readout.alignment = NSTextAlignmentRight;
        slider.readout.font = [NSFont monospacedDigitSystemFontOfSize:12 weight:NSFontWeightRegular];
        [slider.readout.widthAnchor constraintEqualToConstant:60].active = YES;
        slider.continuous = YES;
        slider.tag = (NSInteger)s->spacing.count;
        [slider setAccessibilityLabel:[control[0] stringByAppendingString:@" spacing in pixels"]];
        [s->spacing addObject:slider];
        [rows addObject:row(@[label, slider, slider.readout])];
    }
    s->spacing[3].toolTip = @"Space between paragraphs.";
    s->spacing[4].toolTip = @"Indent the first line of each paragraph. Below zero, indent the other lines instead, as in a list.";
    s->spacing[5].toolTip = @"Distance between tab stops. Auto is eight spaces.";
    s->spacing[5].readout.stringValue = @"Auto";
    s->spacing[0].toolTip = @"Arabic script stays joined and ignores letter spacing.";
    s->lineLimit = popup(s, @selector(change:), @"Line limit");
    [s->lineLimit addItemsWithTitles:@[@"No limit", @"1", @"2", @"3", @"4", @"5"]];
    s->lineLimit.toolTip = @"End the last allowed line with an ellipsis when text remains.";
    s->lineBreaks = popup(s, @selector(change:), @"Line breaks");
    [s->lineBreaks addItemsWithTitles:@[@"Fill each line", @"Even spacing", @"Equal lengths"]];
    s->lineBreaks.toolTip = @"Even spacing weighs the whole paragraph. Equal lengths suits captions and titles.";
    s->punctuation = popup(s, @selector(change:), @"Chinese and Japanese punctuation");
    [s->punctuation addItemsWithTitles:@[@"Full width", @"Trim pairs", @"Trim pairs and edges"]];
    s->punctuation.toolTip = @"Remove the blank half of Chinese and Japanese punctuation where marks meet.";
    s->direction2 = popup(s, @selector(change:), @"Paragraph direction");
    [s->direction2 addItemsWithTitles:@[@"From the text", @"Left to right", @"Right to left"]];
    s->direction2.toolTip = @"Order of mixed scripts, and the side where paragraphs begin.";
    s->autospace = [NSButton checkboxWithTitle:@"Space Chinese and Japanese from other scripts" target:s action:@selector(change:)];
    s->autospace.toolTip = @"Add an eighth of a character beside letters and digits.";
    s->ruby = [NSButton checkboxWithTitle:@"Read {text|reading} as ruby" target:s action:@selector(change:)];
    s->ruby.toolTip = @"Set small readings beside the text. Use {text|a|b} for one reading per character.";
    s->palette = popup(s, @selector(change:), @"Color palette");
    s->palette.toolTip = @"Choose a palette for fonts with color glyphs.";
    NSTextField *limit = [NSTextField labelWithString:@"Line limit"], *colors = [NSTextField labelWithString:@"Palette"],
        *marks = [NSTextField labelWithString:@"Punctuation"], *breaks = [NSTextField labelWithString:@"Line breaks"],
        *order = [NSTextField labelWithString:@"Direction"];
    for (NSView *label in @[limit, colors, marks, breaks, order]) [label.widthAnchor constraintEqualToConstant:76].active = YES;
    s->paletteRow = row(@[colors, s->palette]);
    s->paletteRow.hidden = YES;
    s->overflow = popup(s, @selector(change:), @"Text over the line limit");
    [s->overflow addItemsWithTitles:@[@"Ellipsis", @"Cut off"]];
    s->overflow.toolTip = @"How the last allowed line ends when text remains.";
    s->hyphens = popup(s, @selector(pickHyphens:), @"Hyphenation");
    [s->hyphens addItemsWithTitles:@[@"At soft hyphens only", @"Choose Patterns…"]];
    s->hyphens.toolTip = @"Break words with a pattern file, such as those of the TeX hyphenation project.";
    s->stops = [NSMutableArray new];
    s->tabStops = [NSTextField textFieldWithString:@""];
    s->tabStops.placeholderString = @"Listed stops, e.g. 120, 240";
    s->tabStops.toolTip = @"Increasing distances from the start of the line, in pixels. Regular stops follow the last one.";
    s->tabStops.delegate = s;
    [s->tabStops setAccessibilityLabel:@"Listed tab stops"];
    flexible(s->tabStops);
    NSTextField *hyphenLabel = [NSTextField labelWithString:@"Hyphens"], *stopLabel = [NSTextField labelWithString:@""];
    for (NSView *label in @[hyphenLabel, stopLabel]) [label.widthAnchor constraintEqualToConstant:76].active = YES;
    [rows addObject:row(@[stopLabel, s->tabStops])];
    [rows addObjectsFromArray:@[separator(), row(@[limit, s->lineLimit, s->overflow]), row(@[breaks, s->lineBreaks]), row(@[hyphenLabel, s->hyphens]), row(@[order, s->direction2]), row(@[marks, s->punctuation]), s->autospace, s->ruby, s->paletteRow,
        row(@[[NSView new], [NSButton buttonWithTitle:@"Reset" target:s action:@selector(resetParagraph:)]])]];
    s->paragraphControls = column(rows, 12);
    s->paragraphControls.translatesAutoresizingMaskIntoConstraints = NO;
    NSView *panel = s->paragraphPanel.contentView;
    [panel addSubview:s->paragraphControls];
    [NSLayoutConstraint activateConstraints:@[
        [s->paragraphControls.topAnchor constraintEqualToAnchor:panel.topAnchor constant:18],
        [s->paragraphControls.leadingAnchor constraintEqualToAnchor:panel.leadingAnchor constant:20],
        [s->paragraphControls.widthAnchor constraintEqualToConstant:340]
    ]];
    [s->paragraphPanel setContentSize:NSMakeSize(380, ceil(s->paragraphControls.fittingSize.height) + 32)];
}

static NSStackView *effectRow(OTState *s, NSString *title, NSInteger which, double low, double high, NSString *help, NSInteger color) {
    NSTextField *label = [NSTextField labelWithString:title];
    [label.widthAnchor constraintEqualToConstant:76].active = YES;
    OTAxisSlider *slider = [OTAxisSlider sliderWithValue:0 minValue:low maxValue:high target:s action:@selector(moveEffect:)];
    slider.tag = which;
    slider.continuous = YES;
    slider.toolTip = help;
    slider.readout = [NSTextField labelWithString:@""];
    slider.readout.alignment = NSTextAlignmentRight;
    slider.readout.font = [NSFont monospacedDigitSystemFontOfSize:12 weight:NSFontWeightRegular];
    [slider.readout.widthAnchor constraintEqualToConstant:50].active = YES;
    [slider setAccessibilityLabel:title];
    s->effects[(NSUInteger)which] = slider;
    NSView *last = color < 0 ? [NSView new] : s->colors[(NSUInteger)color];
    if (color < 0) [last.widthAnchor constraintEqualToConstant:44].active = YES;
    return row(@[label, slider, slider.readout, last]);
}
static void makeEffectsPanel(OTState *s) {
    s->effectsPanel = [[NSPanel alloc] initWithContentRect:NSMakeRect(0, 0, 380, 240)
        styleMask:NSWindowStyleMaskTitled | NSWindowStyleMaskClosable backing:NSBackingStoreBuffered defer:NO];
    s->effectsPanel.title = @"Effects";
    s->effectsPanel.releasedWhenClosed = NO;
    NSColorPanel.sharedColorPanel.showsAlpha = YES;
    s->colors = [NSMutableArray new];
    for (NSString *name in @[@"Text color", @"Second gradient color", @"Outline color", @"Shadow color", @"Glow color", @"Box color",
        @"Middle gradient color", @"Highlight color", @"Underline color", @"Emphasis color"]) {
        NSColorWell *well = [NSColorWell new];
        well.target = s;
        well.action = s->colors.count >= OT_UNDERLINE_COLOR ? @selector(pickInk:) : @selector(changeEffects:);
        [well setAccessibilityLabel:name];
        [well.widthAnchor constraintEqualToConstant:44].active = YES;
        [well.heightAnchor constraintEqualToConstant:24].active = YES;
        [s->colors addObject:well];
    }
    s->effects = [NSMutableArray new];
    for (int i = 0; i < OT_EFFECT_COUNT; ++i) [s->effects addObject:[OTAxisSlider new]];
    s->fill = popup(s, @selector(changeEffects:), @"Text fill");
    [s->fill addItemsWithTitles:@[@"Automatic", @"One color", @"Gradient", @"Three colors"]];
    s->fill.toolTip = @"Automatic follows the window in the preview and is black in exported files.";
    s->box = popup(s, @selector(changeEffects:), @"Box");
    [s->box addItemsWithTitles:@[@"None", @"Whole text", @"Each line"]];
    NSTextField *text = [NSTextField labelWithString:@"Color"], *box = [NSTextField labelWithString:@"Box"];
    for (NSView *label in @[text, box]) [label.widthAnchor constraintEqualToConstant:76].active = YES;
    NSTextField *words = [NSTextField labelWithString:@"Progress"], *mode = [NSTextField labelWithString:@"Style"];
    for (NSView *label in @[words, mode]) [label.widthAnchor constraintEqualToConstant:76].active = YES;
    s->highlightMode = popup(s, @selector(changeEffects:), @"Highlight style");
    [s->highlightMode addItemsWithTitles:@[@"Words so far", @"Current word", @"Words appear"]];
    s->highlight = [OTAxisSlider sliderWithValue:0 minValue:0 maxValue:100 target:s action:@selector(moveHighlight:)];
    s->highlight.readout = [NSTextField labelWithString:@"Off"];
    s->highlight.readout.alignment = NSTextAlignmentRight;
    s->highlight.readout.font = [NSFont monospacedDigitSystemFontOfSize:12 weight:NSFontWeightRegular];
    [s->highlight.readout.widthAnchor constraintEqualToConstant:50].active = YES;
    s->highlight.continuous = YES;
    s->highlight.toolTip = @"Color the text word by word, as in karaoke captions.";
    [s->highlight setAccessibilityLabel:@"Highlighted share of the words in percent"];
    NSStackView *controls = column(@[heading(@"Text"),
        row(@[text, s->fill, s->colors[OT_FILL_COLOR], s->colors[OT_MIDDLE_COLOR], s->colors[OT_SECOND_COLOR]]),
        effectRow(s, @"Angle", OT_ANGLE, 0, 360, @"Direction of the gradient. 0° runs from left to right and 90° from top to bottom.", -1),
        effectRow(s, @"Blur", OT_BLUR, 0, 32, @"Soften the text itself.", -1), separator(),
        heading(@"Highlight"), row(@[words, s->highlight, s->highlight.readout, s->colors[OT_HIGHLIGHT_COLOR]]), row(@[mode, s->highlightMode]), separator(),
        heading(@"Around the text"),
        effectRow(s, @"Outline", OT_OUTLINE, 0, 16, @"Width of the line around the text.", OT_OUTLINE_COLOR),
        effectRow(s, @"Shadow", OT_SHADOW, 0, 24, @"Distance to the right and down.", OT_SHADOW_COLOR),
        effectRow(s, @"Softness", OT_SHADOW_BLUR, 0, 32, @"Blur of the shadow.", -1),
        effectRow(s, @"Glow", OT_GLOW, 0, 48, @"How far the light reaches.", OT_GLOW_COLOR), separator(),
        heading(@"Behind the text"), row(@[box, s->box, s->colors[OT_BOX_COLOR]]),
        effectRow(s, @"Padding", OT_PADDING, 0, 48, @"Space along each line. Half of it is added across the lines.", -1),
        effectRow(s, @"Corners", OT_RADIUS, 0, 48, @"Radius of the rounded corners.", -1),
        row(@[[NSView new], [NSButton buttonWithTitle:@"Reset" target:s action:@selector(resetEffects:)]])], 12);
    controls.translatesAutoresizingMaskIntoConstraints = NO;
    NSView *panel = s->effectsPanel.contentView;
    [panel addSubview:controls];
    [NSLayoutConstraint activateConstraints:@[
        [controls.topAnchor constraintEqualToAnchor:panel.topAnchor constant:18],
        [controls.leadingAnchor constraintEqualToAnchor:panel.leadingAnchor constant:20],
        [controls.widthAnchor constraintEqualToConstant:340]
    ]];
    [s resetEffects:nil];
    [s->effectsPanel setContentSize:NSMakeSize(380, ceil(controls.fittingSize.height) + 32)];
}

static NSPanel *makePanel(NSString *title, NSArray<NSView *> *rows) {
    NSPanel *panel = [[NSPanel alloc] initWithContentRect:NSMakeRect(0, 0, 380, 240)
        styleMask:NSWindowStyleMaskTitled | NSWindowStyleMaskClosable backing:NSBackingStoreBuffered defer:NO];
    panel.title = title;
    panel.releasedWhenClosed = NO;
    NSStackView *controls = column(rows, 12);
    controls.translatesAutoresizingMaskIntoConstraints = NO;
    [panel.contentView addSubview:controls];
    [NSLayoutConstraint activateConstraints:@[
        [controls.topAnchor constraintEqualToAnchor:panel.contentView.topAnchor constant:18],
        [controls.leadingAnchor constraintEqualToAnchor:panel.contentView.leadingAnchor constant:20],
        [controls.widthAnchor constraintEqualToConstant:340]
    ]];
    [panel setContentSize:NSMakeSize(380, ceil(controls.fittingSize.height) + 32)];
    return panel;
}
static NSStackView *labeled(NSString *title, NSArray<NSView *> *views) {
    NSTextField *label = [NSTextField labelWithString:title];
    [label.widthAnchor constraintEqualToConstant:76].active = YES;
    return row([@[label] arrayByAddingObjectsFromArray:views]);
}
static NSPopUpButton *styleMenu(OTState *s, NSString *name, NSInteger bits, NSArray<NSString *> *titles, NSString *help) {
    NSPopUpButton *menu = popup(s, @selector(changeCharacter:), name);
    [menu addItemsWithTitles:titles];
    menu.tag = bits;
    menu.toolTip = help;
    return menu;
}
static NSButton *styleBox(OTState *s, NSString *title, NSInteger bits, NSString *help) {
    NSButton *box = [NSButton checkboxWithTitle:title target:s action:@selector(changeCharacter:)];
    box.tag = bits;
    box.toolTip = help;
    return box;
}
static void makeCharactersPanel(OTState *s) {
    s->lineStyle = styleMenu(s, @"Underline style", OT_LINE_MASK | OT_UNDERLINE, @[@"Solid", @"Double", @"Dotted", @"Dashed", @"Wavy"], @"Choosing a style also underlines the text.");
    s->lineColored = styleBox(s, @"Own color", OT_LINE_COLORED | OT_UNDERLINE, @"Without its own color, an underline takes the color of the text.");
    s->raise = styleMenu(s, @"Position", OT_POSITION_MASK, @[@"Normal", @"Superscript", @"Subscript"], @"Shrink and move the text by the amounts that the font recommends.");
    const NSInteger marks = OT_EMPHASIS_MASK | OT_OPEN | OT_EMPHASIS_COLORED;
    s->emphasis = styleMenu(s, @"Emphasis mark", marks, @[@"None", @"Dot", @"Circle", @"Double circle", @"Triangle", @"Sesame"], @"Small marks beside each character, as in Chinese and Japanese.");
    s->emphasisOpen = styleBox(s, @"Open", marks, @"Use the outlined form of the mark.");
    s->emphasisColored = styleBox(s, @"Own color", marks, @"Without its own color, a mark takes the color of the text.");
    s->digits = styleMenu(s, @"Upright digits", OT_DIGITS_MASK, @[@"Off", @"Up to 2", @"Up to 3", @"Up to 4"], @"In vertical text, set short numbers upright in the space of one character.");
    s->combine = styleBox(s, @"Fit the selection into one character", OT_COMBINE, @"In vertical text, set the selected text upright in the space of one character.");
    NSButton *insert = [NSButton buttonWithTitle:@"Insert Image…" target:s action:@selector(insertImage:)];
    insert.toolTip = @"Put a PNG image in the text at the caret.";
    s->charactersPanel = makePanel(@"Characters", @[caption(@"Changes apply to the selection, or to all of the text."),
        heading(@"Underline"), labeled(@"Style", @[s->lineStyle]), labeled(@"", @[s->lineColored, [NSView new], s->colors[OT_UNDERLINE_COLOR]]), separator(),
        labeled(@"Position", @[s->raise]), separator(),
        heading(@"Emphasis marks"), labeled(@"Mark", @[s->emphasis, s->emphasisOpen]), labeled(@"", @[s->emphasisColored, [NSView new], s->colors[OT_EMPHASIS_COLOR]]), separator(),
        heading(@"In vertical text"), labeled(@"Digits", @[s->digits]), s->combine,
        row(@[[NSView new], [NSButton buttonWithTitle:@"Clear Styles" target:s action:@selector(clearStyles:)]]), separator(),
        heading(@"Images"), row(@[insert, [NSView new]]),
        effectRow(s, @"Height", OT_IMAGE_HEIGHT, 0, 400, @"Height of every image in the text.", -1),
        effectRow(s, @"Lower by", OT_IMAGE_DROP, -100, 100, @"How far images reach below the line of the text.", -1)]);
    for (NSNumber *which in @[@(OT_IMAGE_HEIGHT), @(OT_IMAGE_DROP)]) [s moveEffect:s->effects[which.unsignedIntegerValue]];
}
static void makeShapePanel(OTState *s) {
    s->shape = popup(s, @selector(changeEffects:), @"Shape of the line");
    [s->shape addItemsWithTitles:@[@"Straight", @"Arc", @"Circle", @"Wave", @"Custom path"]];
    s->shape.toolTip = @"Horizontal text can follow a curve. More lines run beside the first.";
    s->pathField = [NSTextField textFieldWithString:@"M 0 200 Q 200 0 400 200"];
    s->pathField.delegate = s;
    s->pathField.toolTip = @"One outline in SVG path syntax, in pixels.";
    [s->pathField setAccessibilityLabel:@"Custom path"];
    flexible(s->pathField);
    s->pathNote = caption(@"Enter one outline in SVG path syntax.");
    s->pathNote.textColor = NSColor.systemRedColor;
    s->shapePanel = makePanel(@"Shape", @[labeled(@"Line", @[s->shape]),
        effectRow(s, @"Size", OT_PATH_SIZE, 100, 1000, @"Width of the curve.", -1), labeled(@"Path", @[s->pathField]), s->pathNote,
        separator(), effectRow(s, @"Rotation", OT_ROTATE, -180, 180, @"Turn the text clockwise.", -1),
        row(@[[NSView new], [NSButton buttonWithTitle:@"Reset" target:s action:@selector(resetShape:)]])]);
    [s resetShape:nil];
}

static void installMenus(void) {
    if (NSApp.mainMenu) return;
    NSMenu *bar = [NSMenu new];
    NSMenu *app = [[NSMenu alloc] initWithTitle:@"OttoText 2"];
    [app addItemWithTitle:@"Quit OttoText 2" action:@selector(terminate:) keyEquivalent:@"q"];
    [bar addItemWithTitle:@"OttoText 2" action:nil keyEquivalent:@""].submenu = app;
    NSMenu *file = [[NSMenu alloc] initWithTitle:@"File"];
    [file addItemWithTitle:@"Add Fonts…" action:@selector(openFonts:) keyEquivalent:@"o"];
    [file addItemWithTitle:@"Export…" action:@selector(showExport:) keyEquivalent:@"e"];
    [file addItem:NSMenuItem.separatorItem];
    [file addItemWithTitle:@"Close Window" action:@selector(performClose:) keyEquivalent:@"w"];
    [bar addItemWithTitle:@"File" action:nil keyEquivalent:@""].submenu = file;
    NSMenu *edit = [[NSMenu alloc] initWithTitle:@"Edit"];
    [edit addItemWithTitle:@"Undo" action:@selector(undo:) keyEquivalent:@"z"];
    [edit addItemWithTitle:@"Redo" action:@selector(redo:) keyEquivalent:@"Z"];
    [edit addItem:NSMenuItem.separatorItem];
    [edit addItemWithTitle:@"Cut" action:@selector(cut:) keyEquivalent:@"x"];
    [edit addItemWithTitle:@"Copy" action:@selector(copy:) keyEquivalent:@"c"];
    [edit addItemWithTitle:@"Paste" action:@selector(paste:) keyEquivalent:@"v"];
    [edit addItemWithTitle:@"Insert Image…" action:@selector(insertImage:) keyEquivalent:@"I"];
    [edit addItemWithTitle:@"Select All" action:@selector(selectAll:) keyEquivalent:@"a"];
    [bar addItemWithTitle:@"Edit" action:nil keyEquivalent:@""].submenu = edit;
    NSMenu *format = [[NSMenu alloc] initWithTitle:@"Format"];
    [format addItemWithTitle:@"Bold" action:@selector(toggleStyle:) keyEquivalent:@"b"].tag = 0;
    [format addItemWithTitle:@"Italic" action:@selector(toggleStyle:) keyEquivalent:@"i"].tag = 1;
    [format addItemWithTitle:@"Underline" action:@selector(toggleStyle:) keyEquivalent:@"u"].tag = 2;
    [format addItemWithTitle:@"Strikethrough" action:@selector(toggleStyle:) keyEquivalent:@"X"].tag = 3;
    [format addItem:NSMenuItem.separatorItem];
    [format addItemWithTitle:@"Bigger" action:@selector(stepSize:) keyEquivalent:@"+"].tag = 4;
    [format addItemWithTitle:@"Smaller" action:@selector(stepSize:) keyEquivalent:@"-"].tag = -4;
    [format addItem:NSMenuItem.separatorItem];
    NSArray *panels = @[@[@"Typography…", @"showType:", @"t"], @[@"Characters…", @"showCharacters:", @"c"],
        @[@"Paragraph…", @"showParagraph:", @"p"], @[@"Shape…", @"showShape:", @"s"], @[@"Effects…", @"showEffects:", @"f"]];
    for (NSArray *panel in panels) {
        NSMenuItem *item = [format addItemWithTitle:panel[0] action:NSSelectorFromString(panel[1]) keyEquivalent:panel[2]];
        item.keyEquivalentModifierMask = NSEventModifierFlagCommand | NSEventModifierFlagOption;
    }
    [bar addItemWithTitle:@"Format" action:nil keyEquivalent:@""].submenu = format;
    NSApp.mainMenu = bar;
}

static OTState *state(OTWindow *window) { return (__bridge OTState *)(void *)window; }
OTWindow *ot_open(void) {
    @autoreleasepool {
        if (!NSThread.isMainThread) { fail(@"Inspector must run on the main thread"); return NULL; }
        [NSApplication sharedApplication];
        [NSApp setActivationPolicy:NSApplicationActivationPolicyRegular];
        installMenus();
        OTState *s = [OTState new];
        s->window = [[NSWindow alloc] initWithContentRect:NSMakeRect(0, 0, 1060, 720)
            styleMask:NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskResizable | NSWindowStyleMaskMiniaturizable
            backing:NSBackingStoreBuffered defer:NO];
        if (!s->window) { fail(@"AppKit could not create a window"); return NULL; }
        s->window.title = @"OttoText 2";
        s->window.releasedWhenClosed = NO;
        s->window.contentMinSize = NSMakeSize(790, 672);
        s->window.delegate = s;
        s->selection = [NSMutableArray new];
        s->glyphs = [NSMutableArray new];
        s->caretFace = -1;
        NSView *content = s->window.contentView;
        NSStackView *workspace = makeWorkspace(s);
        NSStackView *sidebar = makeSidebar(s);
        NSBox *divider = separator();
        for (NSView *view in @[workspace, divider, sidebar]) {
            view.translatesAutoresizingMaskIntoConstraints = NO;
            [content addSubview:view];
        }
        [NSLayoutConstraint activateConstraints:@[
            [workspace.topAnchor constraintEqualToAnchor:content.topAnchor constant:20],
            [workspace.bottomAnchor constraintEqualToAnchor:content.bottomAnchor constant:-18],
            [workspace.leadingAnchor constraintEqualToAnchor:content.leadingAnchor constant:24],
            [workspace.trailingAnchor constraintEqualToAnchor:divider.leadingAnchor constant:-24],
            [divider.topAnchor constraintEqualToAnchor:content.topAnchor],
            [divider.bottomAnchor constraintEqualToAnchor:content.bottomAnchor],
            [divider.widthAnchor constraintEqualToConstant:1],
            [sidebar.leadingAnchor constraintEqualToAnchor:divider.trailingAnchor constant:22],
            [sidebar.trailingAnchor constraintEqualToAnchor:content.trailingAnchor constant:-22],
            [sidebar.topAnchor constraintEqualToAnchor:content.topAnchor constant:22],
            [sidebar.widthAnchor constraintEqualToConstant:230]
        ]];
        makeTypePanel(s);
        makeParagraphPanel(s);
        makeEffectsPanel(s);
        makeCharactersPanel(s);
        makeShapePanel(s);
        s->window.initialFirstResponder = s->input;
        [s->window registerForDraggedTypes:@[NSPasteboardTypeFileURL]];
        [s->window center]; [s->window makeKeyAndOrderFront:nil];
        [NSApp finishLaunching]; [NSApp activateIgnoringOtherApps:YES];
        return (OTWindow *)(__bridge_retained void *)s;
    }
}
static NSString *fontName(const uint8_t *bytes, int32_t count, NSString *fallback) {
    if (count <= 0) return fallback;
    return [[NSString alloc] initWithBytes:bytes length:count encoding:NSUTF16BigEndianStringEncoding] ?: fallback;
}
void ot_set_justify(OTWindow *w, int32_t choice) { [state(w)->justify selectItemAtIndex:choice]; }
int32_t ot_justify(OTWindow *w) { return (int32_t)state(w)->justify.indexOfSelectedItem; }
double ot_spacing(OTWindow *w, int32_t which) { return state(w)->spacing[which].doubleValue; }
int32_t ot_punctuation(OTWindow *w) { return (int32_t)state(w)->punctuation.indexOfSelectedItem; }
double ot_highlight(OTWindow *w) { return state(w)->highlight.doubleValue / 100; }
int32_t ot_line_breaks(OTWindow *w) { return (int32_t)state(w)->lineBreaks.indexOfSelectedItem; }
int32_t ot_autospace(OTWindow *w) { return state(w)->autospace.state == NSControlStateValueOn; }
int32_t ot_max_lines(OTWindow *w) { return (int32_t)state(w)->lineLimit.indexOfSelectedItem; }
int32_t ot_ruby(OTWindow *w) { return state(w)->ruby.state == NSControlStateValueOn; }
int32_t ot_fill(OTWindow *w) { return (int32_t)state(w)->fill.indexOfSelectedItem; }
int32_t ot_box(OTWindow *w) { return (int32_t)state(w)->box.indexOfSelectedItem; }
double ot_effect(OTWindow *w, int32_t which) { return state(w)->effects[which].doubleValue; }
static uint32_t packed(NSColor *color);
int32_t ot_alignment(OTWindow *w) { return (int32_t)MAX(0, state(w)->alignment.selectedSegment); }
int32_t ot_direction(OTWindow *w) { return (int32_t)state(w)->direction2.indexOfSelectedItem; }
int32_t ot_style(OTWindow *w, int32_t *on) {
    OTState *s = state(w);
    int32_t changed = s->pressed;
    s->pressed = *on = 0;
    for (NSInteger i = 0; i < 4; ++i) if ([s->styles isSelectedForSegment:i]) *on |= 1 << i;
    *on |= (int32_t)s->lineStyle.indexOfSelectedItem << OT_LINE_SHIFT | (int32_t)s->raise.indexOfSelectedItem << OT_POSITION_SHIFT |
        (int32_t)s->emphasis.indexOfSelectedItem << OT_EMPHASIS_SHIFT;
    if (s->digits.indexOfSelectedItem) *on |= (int32_t)(s->digits.indexOfSelectedItem + 1) << OT_DIGITS_SHIFT;
    if (s->emphasisOpen.state) *on |= OT_OPEN;
    if (s->combine.state) *on |= OT_COMBINE;
    if (s->lineColored.state) *on |= OT_LINE_COLORED;
    if (s->emphasisColored.state) *on |= OT_EMPHASIS_COLORED;
    return changed;
}
static NSColor *unpacked(uint32_t rgba) {
    return [NSColor colorWithSRGBRed:(rgba >> 24) / 255.0 green:(rgba >> 16 & 255) / 255.0 blue:(rgba >> 8 & 255) / 255.0 alpha:(rgba & 255) / 255.0];
}
void ot_set_style(OTWindow *w, int32_t on, uint32_t line, uint32_t emphasis) {
    OTState *s = state(w);
    #define SETTLED(bits) (!(s->pressed & (bits)))
    if (SETTLED(OT_LINE_MASK)) [s->lineStyle selectItemAtIndex:(on & OT_LINE_MASK) >> OT_LINE_SHIFT];
    if (SETTLED(OT_POSITION_MASK)) [s->raise selectItemAtIndex:(on & OT_POSITION_MASK) >> OT_POSITION_SHIFT];
    if (SETTLED(OT_DIGITS_MASK)) [s->digits selectItemAtIndex:MAX(0, ((on & OT_DIGITS_MASK) >> OT_DIGITS_SHIFT) - 1)];
    if (SETTLED(OT_COMBINE)) s->combine.state = (on & OT_COMBINE) != 0;
    if (SETTLED(OT_LINE_COLORED)) {
        s->lineColored.state = (on & OT_LINE_COLORED) != 0;
        if ((on & OT_LINE_COLORED) && packed(s->colors[OT_UNDERLINE_COLOR].color) != line) s->colors[OT_UNDERLINE_COLOR].color = unpacked(line);
    }
    if (SETTLED(OT_EMPHASIS_MASK)) {
        [s->emphasis selectItemAtIndex:(on & OT_EMPHASIS_MASK) >> OT_EMPHASIS_SHIFT];
        s->emphasisOpen.state = (on & OT_OPEN) != 0;
        s->emphasisColored.state = (on & OT_EMPHASIS_COLORED) != 0;
        if ((on & OT_EMPHASIS_COLORED) && packed(s->colors[OT_EMPHASIS_COLOR].color) != emphasis) s->colors[OT_EMPHASIS_COLOR].color = unpacked(emphasis);
    }
    #undef SETTLED
    for (NSInteger i = 0; i < 4; ++i)
        if (!(state(w)->pressed & 1 << i)) [state(w)->styles setSelected:(on >> i & 1) != 0 forSegment:i];
}
int32_t ot_hinting(OTWindow *w) { return (int32_t)state(w)->hinting.indexOfSelectedItem; }
void ot_set_hinting(OTWindow *w, int32_t mode) { [state(w)->hinting selectItemAtIndex:mode]; }
static int32_t copied(NSString *value, uint8_t *bytes, int32_t capacity) {
    NSData *data = [value dataUsingEncoding:NSUTF8StringEncoding];
    if (!data || data.length > (NSUInteger)capacity) return 0;
    if (data.length) memcpy(bytes, data.bytes, data.length);
    return (int32_t)data.length;
}
int32_t ot_language(OTWindow *w, uint8_t *bytes, int32_t capacity) {
    @autoreleasepool {
        if (!state(w)->languageEdited) return -1;
        return copied([state(w)->language.stringValue stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceCharacterSet], bytes, capacity);
    }
}
void ot_set_language(OTWindow *w, const uint8_t *bytes, int32_t length) {
    @autoreleasepool { state(w)->language.stringValue = state(w)->shownLanguage = string(bytes, length) ?: @""; }
}
int32_t ot_take_file(OTWindow *w, int32_t *kind, uint8_t *bytes, int32_t capacity) {
    @autoreleasepool {
        OTState *s = state(w);
        NSArray *next = s->addedFiles.firstObject;
        if (!next) return -1;
        [s->addedFiles removeObjectAtIndex:0];
        *kind = s->takenKind = [next[0] intValue];
        s->takenName = [next[1] lastPathComponent];
        return copied(next[1], bytes, capacity);
    }
}
void ot_file_result(OTWindow *w, int32_t face, int32_t failed) {
    @autoreleasepool {
        OTState *s = state(w);
        if (!failed && s->takenKind == 2) {
            if (s->hyphens.numberOfItems == 3) [s->hyphens removeItemAtIndex:1];
            [s->hyphens insertItemWithTitle:s->takenName atIndex:1];
            [s->hyphens selectItemAtIndex:1];
        }
        if (!failed && s->takenKind >= 2) { s->events |= OT_CHANGED; return; }
        if (!failed) {
            s->takenName = nil;
            [s->preferred selectItemAtIndex:face];
            [s->faces selectItemAtIndex:face];
            s->events |= OT_FACE | OT_CHANGED;
            return;
        }
        NSAlert *alert = [NSAlert new];
        alert.messageText = [NSString stringWithFormat:@"“%@” could not be added", s->takenName];
        alert.informativeText = s->takenKind == 2 ? @"Use a pattern file of the TeX hyphenation project, or a list of patterns with spaces between them." :
            s->takenKind == 3 ? @"Images in text must be PNG files. This one may be damaged or too large." :
            @"OttoText reads TrueType, OpenType, WOFF and WOFF2 fonts. This one may be damaged, or keep its letters in a private format.";
        [alert beginSheetModalForWindow:s->window completionHandler:nil];
    }
}
void ot_insert_object(OTWindow *w) {
    @autoreleasepool { OTEditor *input = state(w)->input; [input insertText:@"\uFFFC" replacementRange:input.selectedRange]; }
}
int32_t ot_hyphenate(OTWindow *w) { NSPopUpButton *menu = state(w)->hyphens; return menu.numberOfItems == 3 && menu.indexOfSelectedItem == 1; }
int32_t ot_clip(OTWindow *w) { return state(w)->overflow.indexOfSelectedItem == 1; }
double ot_tab_stop(OTWindow *w, int32_t which) { NSArray *stops = state(w)->stops; return (NSUInteger)which < stops.count ? [stops[(NSUInteger)which] doubleValue] : -1; }
int32_t ot_highlight_mode(OTWindow *w) { return (int32_t)state(w)->highlightMode.indexOfSelectedItem; }
int32_t ot_path(OTWindow *w, uint8_t *bytes, int32_t capacity) {
    @autoreleasepool {
        OTState *s = state(w);
        double d = s->effects[OT_PATH_SIZE].doubleValue, r = d / 2;
        NSString *path = nil;
        switch (s->shape.indexOfSelectedItem) {
            case 1: path = [NSString stringWithFormat:@"M 0 0 A %g %g 0 0 1 %g 0", d * 0.6, d * 0.6, d]; break;
            // Start the circular path at the bottom so centered text lands at the top.
            case 2: path = [NSString stringWithFormat:@"M %g %g A %g %g 0 0 1 %g 0 A %g %g 0 0 1 %g %g", r, d, r, r, r, r, r, r, d]; break;
            case 3: path = [NSString stringWithFormat:@"M 0 0 C %g %g %g %g %g 0 S %g %g %g 0", d / 6, -d / 5, d / 3, -d / 5, r, d * 5 / 6, d / 5, d]; break;
            case 4: path = s->pathField.stringValue; break;
            default: return -1;
        }
        return copied(path, bytes, capacity);
    }
}
void ot_path_result(OTWindow *w, int32_t failed) { state(w)->pathNote.hidden = !failed; }
int32_t ot_gpu_shaping(OTWindow *w) { return state(w)->gpuShaping.state == NSControlStateValueOn; }
void ot_set_gpu_shaping(OTWindow *w, int32_t on) { state(w)->gpuShaping.state = on != 0; }
double ot_scale(OTWindow *w) { return state(w)->window.backingScaleFactor; }
double ot_scroll(OTWindow *w, double limit) {
    OTState *s = state(w);
    s->scroll = round(MIN(MAX(0, limit), MAX(0, s->scroll)));
    return s->scroll;
}
void ot_scroll_to(OTWindow *w, double at) {
    if (at == state(w)->scroll) return;
    state(w)->scroll = at;
    state(w)->events |= OT_CHANGED;
}
static NSUInteger utf8Length(NSString *text, NSUInteger end) {
    return [[text substringToIndex:end] lengthOfBytesUsingEncoding:NSUTF8StringEncoding];
}
void ot_selection(OTWindow *w, int32_t *start, int32_t *end) {
    @autoreleasepool {
        OTState *s = state(w);
        NSRange range = s->input.selectedRange;
        *start = *end = 0;
        if (range.location == NSNotFound || NSMaxRange(range) > s->input.string.length) return;
        *start = (int32_t)utf8Length(s->input.string, range.location);
        *end = (int32_t)utf8Length(s->input.string, NSMaxRange(range));
    }
}
void ot_set_selection(OTWindow *w, int32_t start, int32_t end) {
    @autoreleasepool {
        OTState *s = state(w);
        NSData *data = [s->input.string dataUsingEncoding:NSUTF8StringEncoding];
        if (start < 0 || end < start || (NSUInteger)end > data.length) return;
        NSString *before = string(data.bytes, start), *inside = string((const uint8_t *)data.bytes + start, end - start);
        if (!before || !inside) return;
        s->quiet = YES;
        [s->input setSelectedRange:NSMakeRange(before.length, inside.length)];
        [s->input scrollRangeToVisible:s->input.selectedRange];
        s->quiet = NO;
    }
}
static uint32_t packed(NSColor *color) {
    color = [color colorUsingColorSpace:NSColorSpace.sRGBColorSpace];
    if (!color) return 255;
    CGFloat parts[4] = {color.redComponent, color.greenComponent, color.blueComponent, color.alphaComponent};
    uint32_t rgba = 0;
    for (int i = 0; i < 4; ++i) rgba = rgba << 8 | (uint32_t)lround(MIN(1, MAX(0, parts[i])) * 255);
    return rgba;
}
uint32_t ot_effect_color(OTWindow *w, int32_t which) { return packed(state(w)->colors[which].color); }
int32_t ot_export(OTWindow *w, int32_t *format, uint8_t *path, int32_t capacity) {
    @autoreleasepool {
        NSURL *url = state(w)->exportURL;
        NSData *data = [url.path dataUsingEncoding:NSUTF8StringEncoding];
        if (!data.length || data.length > (NSUInteger)capacity) return -1;
        NSString *kind = url.pathExtension.lowercaseString;
        *format = [kind isEqual:@"svg"] ? 1 : [kind isEqual:@"pdf"] ? 2 : 0;
        memcpy(path, data.bytes, data.length);
        return (int32_t)data.length;
    }
}
void ot_export_result(OTWindow *w, const uint8_t *message, int32_t length) {
    @autoreleasepool {
        OTState *s = state(w);
        s->hint.stringValue = length ? string(message, length) : [NSString stringWithFormat:@"Saved %@.", s->exportURL.lastPathComponent];
        s->hint.textColor = length ? NSColor.systemRedColor : NSColor.secondaryLabelColor;
        s->hint.toolTip = length ? s->hint.stringValue : s->exportURL.path;
    }
}
void ot_palettes(OTWindow *w, int32_t count) {
    OTState *s = state(w);
    [s->palette removeAllItems];
    for (int32_t i = 0; i < count; ++i) [s->palette addItemWithTitle:[NSString stringWithFormat:@"%d", i]];
    s->paletteRow.hidden = count < 2;
    [s->paragraphPanel setContentSize:NSMakeSize(380, ceil(s->paragraphControls.fittingSize.height) + 32)];
}
int32_t ot_palette(OTWindow *w) { return MAX(0, (int32_t)state(w)->palette.indexOfSelectedItem); }
uint32_t ot_text_color(OTWindow *w) {
    __block uint32_t rgba = 255;
    [state(w)->preview.effectiveAppearance performAsCurrentDrawingAppearance:^{
        rgba = packed(NSColor.textColor);
    }];
    return rgba;
}
void ot_set_writing_mode(OTWindow *w, int32_t mode) {
    [state(w)->writingMode selectItemAtIndex:mode];
    [state(w) change:nil];
}
int32_t ot_writing_mode(OTWindow *w) { return (int32_t)state(w)->writingMode.indexOfSelectedItem; }
void ot_type_face(OTWindow *w, const uint8_t *bytes, int32_t count) {
    OTState *s = state(w);
    NSString *title = fontName(bytes, count, @"Font");
    for (NSPopUpButton *menu in @[s->faces, s->preferred]) {
        [menu.menu addItemWithTitle:title action:nil keyEquivalent:@""];
        if (menu.numberOfItems == 1) [menu selectItemAtIndex:0];
    }
    s->preferred.enabled = s->preferred.numberOfItems > 1;
}
int32_t ot_preferred_face(OTWindow *w) { return (int32_t)state(w)->preferred.indexOfSelectedItem; }
static void fitTypePanel(OTState *s) {
    s->variations.hidden = !s->sliders.count;
    [s->typePanel setContentSize:NSMakeSize(380, ceil(s->typeControls.fittingSize.height) + 32)];
}
void ot_type_reset(OTWindow *w) {
    OTState *s = state(w);
    [s->presets removeAllItems];
    [s->presets addItemWithTitle:@"Current axes"];
    [s->presets addItemWithTitle:@"Default instance"];
    for (NSView *v in s->axes.arrangedSubviews.copy) {
        [s->axes removeArrangedSubview:v];
        [v removeFromSuperview];
    }
    [s->sliders removeAllObjects];
    fitTypePanel(s);
}
void ot_type_preset(OTWindow *w, const uint8_t *bytes, int32_t count) {
    NSPopUpButton *popup = state(w)->presets;
    [popup.menu addItemWithTitle:fontName(bytes, count, @"Instance") action:nil keyEquivalent:@""];
}
void ot_type_select_preset(OTWindow *w, int32_t i) { [state(w)->presets selectItemAtIndex:i + 2]; }
void ot_type_axis(OTWindow *w, uint32_t tag, double low, double high, double value) {
    OTState *s = state(w);
    NSString *raw = [NSString stringWithFormat:@"%c%c%c%c", tag >> 24, tag >> 16, tag >> 8, tag];
    NSDictionary *names = @{@"wght": @"Weight", @"wdth": @"Width", @"slnt": @"Slant",
                            @"ital": @"Italic", @"opsz": @"Optical size"};
    NSString *name = names[raw] ?: raw;
    NSTextField *label = [NSTextField labelWithString:name];
    label.toolTip = raw;
    [label.widthAnchor constraintEqualToConstant:76].active = YES;
    OTAxisSlider *slider = [OTAxisSlider sliderWithValue:value minValue:low maxValue:high target:s action:@selector(moveAxis:)];
    slider.readout = [NSTextField labelWithString:axisValue(value)];
    slider.readout.alignment = NSTextAlignmentRight;
    slider.readout.font = [NSFont monospacedDigitSystemFontOfSize:12 weight:NSFontWeightRegular];
    [slider.readout.widthAnchor constraintEqualToConstant:60].active = YES;
    slider.continuous = YES;
    [slider setAccessibilityLabel:name];
    [slider.widthAnchor constraintEqualToConstant:162].active = YES;
    [s->sliders addObject:slider];
    [s->axes addArrangedSubview:row(@[label, slider, slider.readout])];
    [s->axes setFrameSize:s->axes.fittingSize];
    s->axisHeight.constant = MIN(150, s->axes.fittingSize.height);
    fitTypePanel(s);
    [s->axes scrollPoint:NSMakePoint(0, s->axes.isFlipped ? 0 : NSHeight(s->axes.bounds))];
}
static NSString *tagString(uint32_t tag) {
    uint8_t bytes[4] = {(uint8_t)(tag >> 24), (uint8_t)(tag >> 16), (uint8_t)(tag >> 8), (uint8_t)tag};
    return [[NSString alloc] initWithBytes:bytes length:4 encoding:NSASCIIStringEncoding];
}
static NSString *scriptTitle(uint32_t script) {
    NSDictionary *names = @{@"latn": @"Latin", @"arab": @"Arabic", @"cyrl": @"Cyrillic",
                            @"hani": @"Han", @"kana": @"Kana", @"hang": @"Hangul", @"dev2": @"Devanagari",
                            @"hebr": @"Hebrew", @"thai": @"Thai", @"bng2": @"Bengali", @"tml2": @"Tamil",
                            @"gjr2": @"Gujarati", @"gur2": @"Gurmukhi", @"tel2": @"Telugu", @"knd2": @"Kannada", @"mlm2": @"Malayalam"};
    NSString *tag = tagString(script);
    return names[tag] ?: tag;
}
void ot_add_sample(OTWindow *w, const uint8_t *name, int32_t nameLength, const uint8_t *text, int32_t textLength) {
    NSPopUpButton *samples = state(w)->samples;
    [samples addItemWithTitle:string(name, nameLength)];
    samples.lastItem.representedObject = string(text, textLength);
}
void ot_summary(OTWindow *w, int32_t lines, int32_t glyphs, int32_t missing, int32_t clipped, int32_t metal) {
    @autoreleasepool {
        OTState *s = state(w);
        NSString *unit = ot_writing_mode(w) ? @"column" : @"line";
        s->summary.stringValue = [NSString stringWithFormat:@"%d %@%@   ·   %d glyph%@   ·   %@",
            lines, unit, lines == 1 ? @"" : @"s", glyphs, glyphs == 1 ? @"" : @"s", metal ? @"Metal" : @"CPU"];
        [s->preview setAccessibilityValue:s->input.string];
        s->hint.textColor = NSColor.secondaryLabelColor;
        if (missing) {
            s->hint.stringValue = [NSString stringWithFormat:@"%d missing glyph%@. Try a different sample or load another font.",
                missing, missing == 1 ? @"" : @"s"];
            s->hint.textColor = NSColor.systemOrangeColor;
        } else if (clipped == 2) {
            s->hint.stringValue = @"Scroll the preview to see the rest of the text.";
        } else if (clipped) {
            s->hint.stringValue = @"Some text is outside the preview. Reduce the font size or enlarge the window.";
        } else if (!s->input.string.length) {
            s->hint.stringValue = @"Type above or choose a sample to get started.";
        } else {
            s->hint.stringValue = @"Click a letter to inspect its font, or drag to select. Type to change the text.";
        }
        s->hint.toolTip = s->hint.stringValue;
    }
}
void ot_context(OTWindow *w, int32_t face, uint32_t script, int32_t rtl, int32_t anchor, int32_t caret) {
    @autoreleasepool {
        OTState *s = state(w);
        s->caretFace = face;
        BOOL hasFont = face >= 0 && face < s->faces.numberOfItems;
        s->fallback.stringValue = hasFont && face != ot_preferred_face(w) ? @"Fallback font" : @"";
        s->fontName.stringValue = hasFont ? [s->faces itemTitleAtIndex:face] : @"No font at caret";
        s->fontName.toolTip = s->fontName.stringValue;
        s->scriptName.stringValue = hasFont ? scriptTitle(script) : @"—";
        s->direction.stringValue = !hasFont ? @"—" : ot_writing_mode(w) ? @"Top to bottom" :
            rtl ? @"Right to left" : @"Left to right";
        BOOL range = anchor != caret;
        s->positionLabel.stringValue = range ? @"UTF-8 selection" : @"UTF-8 offset";
        s->position.stringValue = range ? [NSString stringWithFormat:@"%d–%d", MIN(anchor, caret), MAX(anchor, caret)]
                                        : [NSString stringWithFormat:@"%d", caret];
        s->combine.enabled = ot_writing_mode(w) && (range || s->combine.state);
        s->digits.enabled = ot_writing_mode(w) != 0;
        s->apply.title = range ? @"Apply to selection" : @"Apply to all";
    }
}
void ot_preview_error(OTWindow *w, const uint8_t *message, int32_t length) {
    @autoreleasepool {
        OTState *s = state(w);
        s->bitmap = nil;
        [s->selection removeAllObjects];
        [s->glyphs removeAllObjects];
        s->caret = NSZeroRect;
        s->preview.needsDisplay = YES;
        [s->preview setAccessibilityValue:@""];
        s->summary.stringValue = @"Preview unavailable";
        s->hint.stringValue = string(message, length);
        s->hint.textColor = NSColor.systemRedColor;
        s->hint.toolTip = s->hint.stringValue;
        ot_context(w, -1, 0, 0, 0, 0);
    }
}
void ot_type_feature_list(OTWindow *w, uint32_t script, uint32_t language, int32_t count) {
    NSPopUpButton *menu = state(w)->featureMenu;
    NSString *context = [NSString stringWithFormat:@"%@ (%@)", scriptTitle(script), tagString(script)];
    if (language) context = [context stringByAppendingFormat:@" / %@", tagString(language)];
    [menu removeAllItems];
    NSString *label = count < 0 ? @"Could not read features" : count == 0 ? @"No features" : @"Choose a feature";
    [menu addItemWithTitle:[NSString stringWithFormat:@"%@ for %@", label, context]];
    menu.enabled = count > 0;
}
void ot_type_feature_item(OTWindow *w, uint32_t tag, int32_t required) {
    NSPopUpButton *menu = state(w)->featureMenu;
    NSString *raw = tagString(tag);
    NSDictionary *names = @{@"smcp": @"Small caps", @"c2sc": @"Capitals to small caps",
                            @"kern": @"Kerning", @"liga": @"Standard ligatures",
                            @"dlig": @"Discretionary ligatures", @"frac": @"Fractions",
                            @"calt": @"Contextual alternates", @"rlig": @"Required ligatures",
                            @"init": @"Initial forms", @"medi": @"Medial forms", @"fina": @"Final forms",
                            @"isol": @"Isolated forms", @"mark": @"Mark positioning", @"mkmk": @"Mark to mark",
                            @"ccmp": @"Glyph composition", @"locl": @"Localized forms",
                            @"tnum": @"Tabular figures", @"onum": @"Oldstyle figures"};
    NSString *title = names[raw] ? [NSString stringWithFormat:@"%@ (%@)", names[raw], raw] : raw;
    if (required) title = [title stringByAppendingString:@" (required)"];
    [menu addItemWithTitle:title];
    menu.lastItem.representedObject = raw;
    menu.lastItem.enabled = !required;
}
int32_t ot_type_face_index(OTWindow *w) { return (int32_t)state(w)->faces.indexOfSelectedItem; }
int32_t ot_type_preset_index(OTWindow *w) { return (int32_t)state(w)->presets.indexOfSelectedItem - 2; }
double ot_type_value(OTWindow *w, int32_t i) { return state(w)->sliders[i].doubleValue; }
int32_t ot_type_feature(OTWindow *w, uint8_t *bytes, int32_t capacity) {
    NSData *data = [state(w)->feature.stringValue dataUsingEncoding:NSUTF8StringEncoding];
    if (data.length > (NSUInteger)capacity) return -1;
    [data getBytes:bytes length:data.length];
    return (int32_t)data.length;
}
void ot_close(OTWindow *window) {
    if (!window) return;
    @autoreleasepool { OTState *s = (__bridge_transfer OTState *)(void *)window; [s->window close]; }
}
int32_t ot_poll(OTWindow *window) {
    @autoreleasepool {
        OTState *s = state(window);
        NSEvent *event = [NSApp nextEventMatchingMask:NSEventMaskAny untilDate:[NSDate dateWithTimeIntervalSinceNow:0.03]
                                             inMode:NSDefaultRunLoopMode dequeue:YES];
        if (event) [NSApp sendEvent:event];
        [NSApp updateWindows];
        int32_t events = s->events; s->events = 0; return events;
    }
}
int32_t ot_input(OTWindow *window, uint8_t *bytes, int32_t capacity) {
    @autoreleasepool {
        NSData *data = [state(window)->input.string dataUsingEncoding:NSUTF8StringEncoding];
        if (capacity < 0 || data.length > (NSUInteger)capacity || (!bytes && data.length)) return fail(@"Input exceeds 64 KiB");
        if (data.length) memcpy(bytes, data.bytes, data.length);
        return (int32_t)data.length;
    }
}
int32_t ot_edit(OTWindow *window, int32_t *start, int32_t *end, uint8_t *bytes, int32_t capacity) {
    @autoreleasepool {
        NSMutableArray *queue = state(window)->edits;
        NSArray *edit = queue.firstObject;
        if (!edit) return -1;
        NSData *added = edit[2];
        [queue removeObjectAtIndex:0];
        if (added.length > (NSUInteger)capacity || [edit[1] unsignedIntegerValue] > INT32_MAX) return -2;
        *start = [edit[0] intValue];
        *end = [edit[1] intValue];
        if (added.length) memcpy(bytes, added.bytes, added.length);
        return (int32_t)added.length;
    }
}
void ot_set_input(OTWindow *window, const uint8_t *bytes, int32_t count) {
    @autoreleasepool {
        OTState *s = state(window);
        s->previousInput = string(bytes, count) ?: @"";
        // Text from outside starts over, and its edits cannot be undone.
        s->quiet = YES;
        s->input.string = s->previousInput;
        s->input.selectedRange = NSMakeRange(0, 0);
        [s->input.undoManager removeAllActions];
        s->quiet = NO;
        s->scroll = 0;
        [s->input setNeedsDisplay:YES];
        NSInteger item = [s->samples indexOfItemWithRepresentedObject:s->previousInput];
        [s->samples selectItemAtIndex:item < 0 ? 0 : item];
        [s->edits removeAllObjects];
        s->events |= OT_CHANGED | OT_TEXT | OT_RESET_TEXT;
    }
}
void ot_status(OTWindow *window, const uint8_t *bytes, int32_t count) {
    @autoreleasepool { state(window)->status.stringValue = string(bytes, count) ?: @"Invalid status text"; }
}
double ot_width(OTWindow *window) { return state(window)->preview.bounds.size.width; }
double ot_height(OTWindow *window) { return state(window)->preview.bounds.size.height; }
double ot_size(OTWindow *window) { return round(state(window)->size.doubleValue); }
static NSPoint pointer(OTWindow *w) {
    OTState *s = state(w);
    double turn = s->effects[OT_ROTATE].doubleValue * M_PI / 180;
    double x = s->pointer.x - ot_width(w) / 2, y = s->pointer.y - ot_height(w) / 2;
    if (turn == 0) return s->pointer;
    return NSMakePoint(x * cos(turn) - y * sin(turn) + ot_width(w) / 2, x * sin(turn) + y * cos(turn) + ot_height(w) / 2);
}
double ot_pointer_x(OTWindow *w) { return pointer(w).x; }
double ot_pointer_y(OTWindow *w) { return ot_height(w)-pointer(w).y; }
void ot_rect(OTWindow *w,double x,double y,double width,double height,int32_t selection) {
    OTState *s=state(w); NSRect rect=NSMakeRect(x,ot_height(w)-y-height,width,height);
    if (selection) [s->selection addObject:[NSValue valueWithRect:rect]]; else { [s->selection removeAllObjects]; s->caret=rect; }
    s->preview.needsDisplay=YES;
}
void ot_glyphs_clear(OTWindow *w) { [state(w)->glyphs removeAllObjects]; state(w)->preview.needsDisplay=YES; }
void ot_glyph(OTWindow *w,double x,double y,int32_t glyph,int32_t start,int32_t end) {
    @autoreleasepool {
        // A half-open range, like the offsets shown for a selection.
        NSString *label=[NSString stringWithFormat:start<end ? @"%d [%d–%d]" : @"%d",glyph,start,end];
        [state(w)->glyphs addObject:@{@"at": [NSValue valueWithPoint:NSMakePoint(x,ot_height(w)-y)], @"label": label}];
    }
}
void ot_show(OTWindow *w,const uint8_t *rgba,int32_t width,int32_t height) {
    @autoreleasepool {
        if (!rgba || width<=0 || height<=0) return;
        NSData *data=[NSData dataWithBytes:rgba length:(NSUInteger)width*height*4];
        CGDataProviderRef provider=CGDataProviderCreateWithCFData((__bridge CFDataRef)data);
        // Exported files use sRGB, so the preview does too.
        CGColorSpaceRef cs=CGColorSpaceCreateWithName(kCGColorSpaceSRGB);
        CGImageRef image=CGImageCreate(width,height,8,32,width*4,cs,kCGImageAlphaPremultipliedLast|kCGBitmapByteOrder32Big,provider,NULL,false,kCGRenderingIntentDefault);
        if (image) { state(w)->bitmap=[[NSImage alloc] initWithCGImage:image size:NSMakeSize(width,height)]; CGImageRelease(image); }
        CGColorSpaceRelease(cs); CGDataProviderRelease(provider); state(w)->preview.needsDisplay=YES;
    }
}
