#import <AppKit/AppKit.h>
#import <ImageIO/ImageIO.h>
#import <UniformTypeIdentifiers/UniformTypeIdentifiers.h>
#include <math.h>
#include "ottofont.h"

static NSString *string(const uint8_t *bytes, int32_t length) {
    if (length <= 0 || !bytes) return @"";
    return [[NSString alloc] initWithBytes:bytes length:(NSUInteger)length encoding:NSUTF8StringEncoding] ?: @"";
}
static int32_t give(NSString *text, uint8_t *bytes, int32_t capacity) {
    NSData *data = [text dataUsingEncoding:NSUTF8StringEncoding];
    if (!data || capacity < 0 || data.length > (NSUInteger)capacity) return -1;
    if (data.length) memcpy(bytes, data.bytes, data.length);
    return (int32_t)data.length;
}
/* The same order as StepKind and Tint in ottofont/src/scene.yugo. */
enum { STEP_MOVE, STEP_LINE, STEP_CURVE, STEP_CLOSE, STEP_FILL, STEP_STROKE, STEP_CLIP, STEP_UNCLIP, STEP_TEXT, STEP_IMAGE };
typedef struct { int32_t kind, tint, label; double v[6]; } OFStep;
static NSColor *tint(int32_t which) {
    switch (which) {
        case 0: return NSColor.textBackgroundColor;
        case 1: return [NSColor.labelColor colorWithAlphaComponent:0.06];
        case 2: return NSColor.textColor;
        case 3: return [NSColor.labelColor colorWithAlphaComponent:0.14];
        case 4: return NSColor.secondaryLabelColor;
        case 5: return NSColor.separatorColor;
        case 6: return NSColor.systemBlueColor;
        case 7: return NSColor.systemGrayColor;
        case 8: return NSColor.systemTealColor;
        case 9: return NSColor.systemPurpleColor;
        case 10: return NSColor.systemOrangeColor;
        case 12: return [NSColor.systemBlueColor colorWithAlphaComponent:0.28];
        default: return NSColor.systemRedColor;
    }
}
@interface OFEvent : NSObject {
@public
    int32_t kind, code, clicks, modifiers;
    double x, y, dx, dy;
    NSString *text;
}
@end
@implementation OFEvent
@end

@class OFState;
@interface OFCanvas : NSView {
@public
    __weak OFState *owner;
    NSMutableData *steps;
    NSMutableArray<NSString *> *labels;
    NSString *imagePath;
    id lastImage;
}
- (void)paint;
@end
@interface OFState : NSObject <NSWindowDelegate, NSTextFieldDelegate, NSApplicationDelegate, NSMenuItemValidation> {
@public
    NSWindow *window;
    OFCanvas *canvas;
    NSMutableArray<OFEvent *> *events;
    NSString *taken;
    NSMutableArray<NSTextField *> *fields;
    NSMutableDictionary<NSString *, NSMenu *> *menus;
    NSStackView *tools;
    NSMutableArray<NSButton *> *toolButtons;
    NSTextField *message;
    NSStackView *axes;
    NSWindow *panel;
    NSTextView *writing;
    NSString *edited, *unedited;
    BOOL finished, applied;
}
- (OFEvent *)add:(int32_t)kind;
- (void)resized;
@end

static int32_t modifiers(NSEvent *event) {
    NSEventModifierFlags f = event.modifierFlags;
    return (f & NSEventModifierFlagShift ? OF_SHIFT : 0) | (f & NSEventModifierFlagOption ? OF_OPTION : 0)
        | (f & NSEventModifierFlagControl ? OF_CONTROL : 0) | (f & NSEventModifierFlagCommand ? OF_APPLE : 0);
}
@implementation OFCanvas
- (BOOL)isFlipped { return YES; }
- (BOOL)isOpaque { return YES; }
- (BOOL)acceptsFirstResponder { return YES; }
- (BOOL)acceptsFirstMouse:(NSEvent *)event { return YES; }
- (CGImageRef)image:(NSString *)path {
    if ([path isEqualToString:imagePath]) return (__bridge CGImageRef)lastImage;
    imagePath = path;
    lastImage = nil;
    CGImageSourceRef source = CGImageSourceCreateWithURL((__bridge CFURLRef)[NSURL fileURLWithPath:path], NULL);
    if (source) {
        lastImage = CFBridgingRelease(CGImageSourceCreateImageAtIndex(source, 0, NULL));
        CFRelease(source);
    }
    return (__bridge CGImageRef)lastImage;
}
- (void)paint {
    CGContextRef context = NSGraphicsContext.currentContext.CGContext;
    [tint(0) setFill];
    CGContextFillRect(context, self.bounds);
    CGContextSaveGState(context);
    CGContextBeginPath(context);
    const OFStep *list = steps.bytes;
    for (NSUInteger i = 0; i < steps.length / sizeof(OFStep); ++i) {
        const OFStep *s = &list[i];
        const double *v = s->v;
        switch (s->kind) {
            case STEP_MOVE: CGContextMoveToPoint(context, v[0], v[1]); break;
            case STEP_LINE: if (!CGContextIsPathEmpty(context)) CGContextAddLineToPoint(context, v[0], v[1]); break;
            case STEP_CURVE: if (!CGContextIsPathEmpty(context)) CGContextAddCurveToPoint(context, v[0], v[1], v[2], v[3], v[4], v[5]); break;
            case STEP_CLOSE: if (!CGContextIsPathEmpty(context)) CGContextClosePath(context); break;
            case STEP_FILL:
                if (s->tint == 13) [[NSColor colorWithSRGBRed:v[0] green:v[1] blue:v[2] alpha:v[3]] setFill]; else [tint(s->tint) setFill];
                CGContextFillPath(context); break;
            case STEP_STROKE: [tint(s->tint) setStroke]; CGContextSetLineWidth(context, v[2]); CGContextStrokePath(context); break;
            case STEP_CLIP: CGContextRestoreGState(context); CGContextSaveGState(context); CGContextClip(context); break;
            case STEP_UNCLIP: CGContextRestoreGState(context); CGContextSaveGState(context); CGContextBeginPath(context); break;
            case STEP_TEXT: {
                if (s->label < 0) break;
                NSDictionary *look = @{NSFontAttributeName: [NSFont systemFontOfSize:v[2]], NSForegroundColorAttributeName: tint(s->tint)};
                NSString *text = labels[(NSUInteger)s->label];
                NSSize size = [text sizeWithAttributes:look];
                NSFont *font = look[NSFontAttributeName];
                [text drawAtPoint:NSMakePoint(v[3] > 0 ? v[0] - size.width / 2 : v[0], v[1] - font.ascender) withAttributes:look];
                break;
            }
            case STEP_IMAGE: {
                if (s->label < 0) break;
                CGImageRef image = [self image:labels[(NSUInteger)s->label]];
                if (!image) break;
                CGContextSaveGState(context);
                CGContextConcatCTM(context, CGAffineTransformMake(v[2], v[3], v[4], v[5], v[0], v[1]));
                CGContextSetAlpha(context, 0.4);
                CGContextDrawImage(context, CGRectMake(0, 0, CGImageGetWidth(image), CGImageGetHeight(image)), image);
                CGContextRestoreGState(context);
                CGContextBeginPath(context);
            }
        }
    }
    CGContextRestoreGState(context);
}
- (void)drawRect:(NSRect)rect { [self paint]; }
- (void)setFrameSize:(NSSize)size { [super setFrameSize:size]; [owner resized]; }
- (void)updateTrackingAreas {
    [super updateTrackingAreas];
    for (NSTrackingArea *area in self.trackingAreas) [self removeTrackingArea:area];
    [self addTrackingArea:[[NSTrackingArea alloc] initWithRect:NSZeroRect
        options:NSTrackingMouseMoved | NSTrackingActiveInKeyWindow | NSTrackingInVisibleRect owner:self userInfo:nil]];
}
- (void)mouse:(NSEvent *)event kind:(int32_t)kind {
    OFEvent *e = [owner add:kind];
    NSPoint p = [self convertPoint:event.locationInWindow fromView:nil];
    e->x = p.x; e->y = p.y;
    e->modifiers = modifiers(event);
    if (kind == OF_DOWN || kind == OF_UP) e->clicks = (int32_t)event.clickCount;
}
- (void)mouseDown:(NSEvent *)event { [self.window makeFirstResponder:self]; [self mouse:event kind:OF_DOWN]; }
- (void)mouseDragged:(NSEvent *)event { [self mouse:event kind:OF_DRAG]; }
- (void)mouseUp:(NSEvent *)event { [self mouse:event kind:OF_UP]; }
- (void)mouseMoved:(NSEvent *)event { [self mouse:event kind:OF_HOVER]; }
- (void)scrollWheel:(NSEvent *)event {
    double unit = event.hasPreciseScrollingDeltas ? 1 : 12;
    [self mouse:event kind:OF_SCROLL];
    OFEvent *e = owner->events.lastObject;
    e->dx = event.scrollingDeltaX * unit; e->dy = event.scrollingDeltaY * unit;
}
- (void)magnifyWithEvent:(NSEvent *)event {
    [self mouse:event kind:OF_ZOOM];
    OFEvent *e = owner->events.lastObject;
    e->dx = 1 + event.magnification;
}
- (void)keyDown:(NSEvent *)event {
    NSString *keys = event.charactersIgnoringModifiers;
    unichar key = keys.length ? [keys characterAtIndex:0] : 0;
    int32_t arrow = key == NSLeftArrowFunctionKey ? 0 : key == NSRightArrowFunctionKey ? 1 : key == NSDownArrowFunctionKey ? 2 : key == NSUpArrowFunctionKey ? 3 : -1;
    if (arrow >= 0) {
        OFEvent *e = [owner add:OF_ARROW];
        e->code = arrow;
        e->modifiers = modifiers(event);
        return;
    }
    if (key == ' ') { if (!event.isARepeat) [owner add:OF_SPACE]->code = 1; return; }
    /* Menu keys without Command only work here, so that they can still be typed into fields. */
    if (key == 0x7F) key = NSBackspaceCharacter;
    NSString *wanted = [[NSString stringWithCharacters:&key length:1] lowercaseString];
    for (NSMenuItem *top in NSApp.mainMenu.itemArray) for (NSMenuItem *item in top.submenu.itemArray) {
        if ([item.representedObject isEqual:wanted] && !(modifiers(event) & (OF_APPLE | OF_CONTROL))) { [owner add:OF_COMMAND]->code = (int32_t)item.tag; return; }
    }
    [super keyDown:event];
}
- (void)keyUp:(NSEvent *)event { if ([event.charactersIgnoringModifiers isEqual:@" "]) [owner add:OF_SPACE]; }
- (BOOL)resignFirstResponder { [owner add:OF_SPACE]; return YES; }
- (BOOL)isAccessibilityElement { return YES; }
- (NSString *)accessibilityLabel { return @"Glyph editor"; }
- (NSAccessibilityRole)accessibilityRole { return NSAccessibilityLayoutAreaRole; }
- (NSDragOperation)draggingEntered:(id<NSDraggingInfo>)info { return NSDragOperationCopy; }
- (BOOL)performDragOperation:(id<NSDraggingInfo>)info {
    NSArray<NSURL *> *urls = [info.draggingPasteboard readObjectsForClasses:@[NSURL.class] options:@{NSPasteboardURLReadingFileURLsOnlyKey: @YES}];
    if (!urls.count) return NO;
    [owner add:OF_FILE]->text = urls.firstObject.path;
    return YES;
}
@end

@implementation OFState
- (OFEvent *)add:(int32_t)kind { OFEvent *e = [OFEvent new]; e->kind = kind; e->clicks = 1; [events addObject:e]; return e; }
- (void)resized { if (events) [self add:OF_RESIZE]; }
- (void)perform:(NSMenuItem *)sender {
    NSWindow *front = panel ?: window;
    if ([front.firstResponder isKindOfClass:NSText.class]) {
        SEL text = NSSelectorFromString(@{@"Cut": @"cut:", @"Copy": @"copy:", @"Paste": @"paste:", @"Select All": @"selectAll:", @"Undo": @"undo:", @"Redo": @"redo:"}[sender.title] ?: @"");
        /* Not through NSApp, which finds nothing while another app is in front. */
        if (text && [front.firstResponder tryToPerform:text with:sender]) return;
        if (panel) return;
        [window makeFirstResponder:canvas];
    }
    [self add:OF_COMMAND]->code = (int32_t)sender.tag;
}
- (BOOL)validateMenuItem:(NSMenuItem *)item {
    if (panel) return [@[@"Cut", @"Copy", @"Paste", @"Select All", @"Undo", @"Redo"] containsObject:item.title];
    return !window.attachedSheet;
}
- (void)finish:(NSButton *)sender {
    if (!sender.tag && ![writing.string isEqual:unedited] && panel.visible) {
        NSAlert *alert = [NSAlert new];
        alert.messageText = @"Discard your changes to this text?";
        [alert addButtonWithTitle:@"Keep Editing"];
        [alert addButtonWithTitle:@"Discard"].hasDestructiveAction = YES;
        if ([alert runModal] == NSAlertFirstButtonReturn) return;
    }
    applied = sender.tag == 1;
    finished = YES;
    if (panel.visible) [NSApp stopModal];
}
- (void)press:(NSButton *)sender { [window makeFirstResponder:canvas]; [self add:OF_COMMAND]->code = (int32_t)sender.tag; }
- (void)submit:(NSTextField *)field {
    OFEvent *e = [self add:OF_FIELD];
    e->code = (int32_t)field.tag;
    e->text = field.stringValue;
}
/* The search and the sample text act at once, the others when they are complete. */
- (void)controlTextDidChange:(NSNotification *)note {
    NSTextField *field = note.object;
    if (field.tag == OF_SEARCH || field.tag == OF_SAMPLE) [self submit:field]; else field.identifier = @"changed";
}
- (void)slide:(NSSlider *)slider {
    OFEvent *e = [self add:OF_AXIS];
    e->code = (int32_t)slider.tag;
    e->x = slider.doubleValue;
}
- (void)controlTextDidEndEditing:(NSNotification *)note {
    NSTextField *field = note.object;
    if ([field.identifier isEqual:@"changed"]) { field.identifier = nil; [self submit:field]; }
    if ([note.userInfo[@"NSTextMovement"] integerValue] == NSTextMovementReturn) dispatch_async(dispatch_get_main_queue(), ^{ [self->window makeFirstResponder:self->canvas]; });
}
- (BOOL)control:(NSControl *)control textView:(NSTextView *)view doCommandBySelector:(SEL)command {
    if (command != @selector(cancelOperation:)) return NO;
    control.identifier = nil;
    [control abortEditing];
    [window makeFirstResponder:canvas];
    [self add:OF_RESIZE];
    return YES;
}
- (BOOL)windowShouldClose:(NSWindow *)sender { [self add:OF_CLOSE]; return NO; }
- (NSApplicationTerminateReply)applicationShouldTerminate:(NSApplication *)app { [self add:OF_CLOSE]; return NSTerminateCancel; }
- (void)application:(NSApplication *)app openURLs:(NSArray<NSURL *> *)urls { if (urls.count) [self add:OF_FILE]->text = urls.firstObject.path; }
@end

static OFState *state(OFWindow *w) { return (__bridge OFState *)(void *)w; }
static NSTextField *caption(NSString *text) {
    NSTextField *label = [NSTextField labelWithString:text];
    label.textColor = NSColor.secondaryLabelColor;
    label.font = [NSFont systemFontOfSize:NSFont.smallSystemFontSize];
    return label;
}
/* A plain slider keeps the program waiting while it is dragged. This one lets the picture follow. */
@interface OFSlider : NSSlider @end
@implementation OFSlider
- (void)follow:(NSEvent *)event {
    CGFloat knob = self.knobThickness, room = MAX(1, self.bounds.size.width - knob);
    double share = ([self convertPoint:event.locationInWindow fromView:nil].x - knob / 2) / room;
    self.doubleValue = self.minValue + MIN(1, MAX(0, share)) * (self.maxValue - self.minValue);
    [self sendAction:self.action to:self.target];
}
- (void)mouseDown:(NSEvent *)event { [self follow:event]; }
- (void)mouseDragged:(NSEvent *)event { [self follow:event]; }
- (void)mouseUp:(NSEvent *)event {}
@end
static NSTextField *heading(NSString *text) {
    NSTextField *label = [NSTextField labelWithString:text];
    label.font = [NSFont systemFontOfSize:NSFont.systemFontSize weight:NSFontWeightSemibold];
    return label;
}
static NSView *labeled(NSTextField *field, NSString *title) {
    NSTextField *label = caption(title);
    [label.widthAnchor constraintEqualToConstant:62].active = YES;
    [field setAccessibilityLabel:title];
    NSStackView *row = [NSStackView stackViewWithViews:@[label, field]];
    row.alignment = NSLayoutAttributeFirstBaseline;
    return row;
}
static NSView *pair(NSTextField *one, NSString *first, NSTextField *two, NSString *second) {
    NSTextField *left = caption(first), *right = caption(second);
    [one setAccessibilityLabel:first];
    [two setAccessibilityLabel:second];
    NSStackView *row = [NSStackView stackViewWithViews:@[left, one, right, two]];
    row.alignment = NSLayoutAttributeFirstBaseline;
    row.spacing = 6;
    [left.widthAnchor constraintEqualToConstant:46].active = YES;
    [right.widthAnchor constraintEqualToConstant:40].active = YES;
    [one.widthAnchor constraintEqualToAnchor:two.widthAnchor].active = YES;
    return row;
}
static void buildWindow(OFState *s) {
    s->window = [[NSWindow alloc] initWithContentRect:NSMakeRect(0, 0, 1180, 780)
        styleMask:NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskResizable | NSWindowStyleMaskMiniaturizable
        backing:NSBackingStoreBuffered defer:NO];
    s->window.releasedWhenClosed = NO;
    s->window.title = @"OttoFont";
    s->window.contentMinSize = NSMakeSize(760, 694);
    s->window.delegate = s;
    s->window.tabbingMode = NSWindowTabbingModeDisallowed;
    s->fields = [NSMutableArray new];
    for (NSInteger i = 0; i < OF_FIELD_COUNT; ++i) {
        NSTextField *field = i == OF_SEARCH ? [NSSearchField new] : [NSTextField new];
        field.tag = i;
        field.delegate = s;
        field.usesSingleLineMode = YES;
        field.lineBreakMode = NSLineBreakByTruncatingTail;
        [field setContentHuggingPriority:1 forOrientation:NSLayoutConstraintOrientationHorizontal];
        [field setContentCompressionResistancePriority:1 forOrientation:NSLayoutConstraintOrientationHorizontal];
        [s->fields addObject:field];
    }
    s->fields[OF_SEARCH].placeholderString = @"Search glyphs";
    [s->fields[OF_SEARCH] setAccessibilityLabel:@"Search glyphs"];
    s->fields[OF_SAMPLE].placeholderString = @"Sample text";
    [s->fields[OF_SAMPLE] setAccessibilityLabel:@"Sample text"];
    s->fields[OF_CODES].toolTip = @"Characters that show this glyph, as code points such as 0041, separated by spaces.";
    s->fields[OF_PART].toolTip = @"The name of the selected anchor, or the glyph of the selected component. With nothing selected, type a glyph name to add a component.";
    s->fields[OF_KERN].toolTip = @"The space added between two letters. Click between them in the sample text first.";
    s->fields[OF_FIRST_GROUP].toolTip = @"The kerning group of this glyph when it comes first in a pair. Glyphs of a group are kerned alike.";
    s->fields[OF_SECOND_GROUP].toolTip = @"The kerning group of this glyph when it comes second in a pair. Glyphs of a group are kerned alike.";
    s->fields[OF_STROKE].toolTip = @"Type a width to turn the contours into strokes with round ends and corners.";
    s->fields[OF_OFFSET].toolTip = @"Type a distance to make the shapes bolder, or a negative one to make them lighter.";
    s->fields[OF_CORNERS].toolTip = @"Type a radius to round the selected corners, or all of them.";
    s->fields[OF_SLANT].toolTip = @"Type an angle in degrees to lean the glyph to the right. The baseline stays in place.";
    s->fields[OF_LAYER].toolTip = @"The layer that shows behind the glyph. Type a new name to begin another one, and choose Copy to Layer.";
    s->tools = [NSStackView stackViewWithViews:@[]];
    s->tools.spacing = 4;
    s->axes = [NSStackView stackViewWithViews:@[]];
    s->axes.spacing = 16;
    s->message = [NSTextField wrappingLabelWithString:@""];
    s->message.textColor = NSColor.secondaryLabelColor;
    s->message.selectable = YES;
    [s->message setContentCompressionResistancePriority:1 forOrientation:NSLayoutConstraintOrientationHorizontal];
    NSView *space = [NSView new];
    [space setContentHuggingPriority:1 forOrientation:NSLayoutConstraintOrientationVertical];
    NSStackView *side = [NSStackView stackViewWithViews:@[s->fields[OF_SEARCH], heading(@"Glyph"), labeled(s->fields[OF_NAME], @"Name"),
        labeled(s->fields[OF_CODES], @"Unicode"), labeled(s->fields[OF_WIDTH], @"Width"), labeled(s->fields[OF_LEFT], @"Left side"),
        labeled(s->fields[OF_RIGHT], @"Right side"), labeled(s->fields[OF_LAYER], @"Layer"), heading(@"Selection"), labeled(s->fields[OF_X], @"X"), labeled(s->fields[OF_Y], @"Y"),
        labeled(s->fields[OF_PART], @"Part"), heading(@"Reshape"),
        pair(s->fields[OF_STROKE], @"Stroke", s->fields[OF_OFFSET], @"Offset"), pair(s->fields[OF_CORNERS], @"Corners", s->fields[OF_SLANT], @"Slant"), heading(@"Kerning"), labeled(s->fields[OF_KERN], @"Pair"),
        labeled(s->fields[OF_FIRST_GROUP], @"As first"), labeled(s->fields[OF_SECOND_GROUP], @"As second"), space, s->message]];
    side.orientation = NSUserInterfaceLayoutOrientationVertical;
    side.alignment = NSLayoutAttributeLeading;
    side.spacing = 9;
    [side setCustomSpacing:18 afterView:s->fields[OF_SEARCH]];
    [side setCustomSpacing:18 afterView:side.arrangedSubviews[7]];
    [side setCustomSpacing:18 afterView:side.arrangedSubviews[11]];
    [side setCustomSpacing:18 afterView:side.arrangedSubviews[14]];
    for (NSView *view in side.arrangedSubviews) [view.widthAnchor constraintEqualToAnchor:side.widthAnchor].active = YES;
    s->canvas = [OFCanvas new];
    NSBox *divider = [NSBox new];
    divider.boxType = NSBoxSeparator;
    NSView *content = s->window.contentView;
    for (NSView *view in @[s->tools, s->axes, s->canvas, divider, side, s->fields[OF_SAMPLE]]) {
        view.translatesAutoresizingMaskIntoConstraints = NO;
        [content addSubview:view];
    }
    [NSLayoutConstraint activateConstraints:@[
        [s->tools.topAnchor constraintEqualToAnchor:content.topAnchor constant:8],
        [s->tools.leadingAnchor constraintEqualToAnchor:content.leadingAnchor constant:12],
        [s->axes.centerYAnchor constraintEqualToAnchor:s->tools.centerYAnchor],
        [s->axes.leadingAnchor constraintGreaterThanOrEqualToAnchor:s->tools.trailingAnchor constant:16],
        [s->axes.trailingAnchor constraintEqualToAnchor:divider.leadingAnchor constant:-14],
        [s->canvas.topAnchor constraintEqualToAnchor:s->tools.bottomAnchor constant:8],
        [s->canvas.leadingAnchor constraintEqualToAnchor:content.leadingAnchor],
        [s->canvas.trailingAnchor constraintEqualToAnchor:divider.leadingAnchor],
        [s->fields[OF_SAMPLE].topAnchor constraintEqualToAnchor:s->canvas.bottomAnchor constant:8],
        [s->fields[OF_SAMPLE].leadingAnchor constraintEqualToAnchor:content.leadingAnchor constant:12],
        [s->fields[OF_SAMPLE].trailingAnchor constraintEqualToAnchor:divider.leadingAnchor constant:-12],
        [s->fields[OF_SAMPLE].bottomAnchor constraintEqualToAnchor:content.bottomAnchor constant:-10],
        [divider.topAnchor constraintEqualToAnchor:content.topAnchor],
        [divider.bottomAnchor constraintEqualToAnchor:content.bottomAnchor],
        [divider.widthAnchor constraintEqualToConstant:1],
        [side.leadingAnchor constraintEqualToAnchor:divider.trailingAnchor constant:14],
        [side.trailingAnchor constraintEqualToAnchor:content.trailingAnchor constant:-14],
        [side.topAnchor constraintEqualToAnchor:content.topAnchor constant:12],
        [side.bottomAnchor constraintEqualToAnchor:content.bottomAnchor constant:-12],
        [side.widthAnchor constraintEqualToConstant:216]]];
    [s->canvas registerForDraggedTypes:@[NSPasteboardTypeFileURL]];
}
OFWindow *of_open(int32_t visible) {
    @autoreleasepool {
        if (!NSThread.isMainThread) return NULL;
        [NSApplication sharedApplication];
        OFState *s = [OFState new];
        s->toolButtons = [NSMutableArray new];
        s->menus = [NSMutableDictionary new];
        if (visible) {
            [NSApp setActivationPolicy:NSApplicationActivationPolicyRegular];
            NSMenu *bar = [NSMenu new], *app = [NSMenu new];
            [bar addItemWithTitle:@"" action:nil keyEquivalent:@""].submenu = app;
            [app addItemWithTitle:@"Hide OttoFont" action:@selector(hide:) keyEquivalent:@"h"];
            [app addItem:NSMenuItem.separatorItem];
            [app addItemWithTitle:@"Quit OttoFont" action:@selector(terminate:) keyEquivalent:@"q"];
            NSApp.mainMenu = bar;
            NSApp.delegate = s;
            buildWindow(s);
        } else s->canvas = [OFCanvas new];
        s->canvas->owner = s;
        s->canvas->steps = [NSMutableData new];
        s->canvas->labels = [NSMutableArray new];
        s->events = [NSMutableArray new];
        return (OFWindow *)(__bridge_retained void *)s;
    }
}
void of_close(OFWindow *w) {
    if (!w) return;
    @autoreleasepool {
        OFState *s = (__bridge_transfer OFState *)(void *)w;
        if (NSApp.delegate == s) NSApp.delegate = nil;
        s->window.delegate = nil;
        [s->window close];
    }
}
void of_menu(OFWindow *w, const uint8_t *menu, int32_t menu_length, const uint8_t *title, int32_t length, uint32_t key, int32_t flags, int32_t command) {
    @autoreleasepool {
        OFState *s = state(w);
        NSString *name = string(menu, menu_length);
        NSMenu *into = s->menus[name];
        if (!into) {
            into = s->menus[name] = [[NSMenu alloc] initWithTitle:name];
            [NSApp.mainMenu addItemWithTitle:name action:nil keyEquivalent:@""].submenu = into;
        }
        if (!length) { [into addItem:NSMenuItem.separatorItem]; return; }
        unichar character = (unichar)key;
        NSString *shown = key ? [NSString stringWithCharacters:&character length:1] : @"";
        NSMenuItem *item = [into addItemWithTitle:string(title, length) action:@selector(perform:) keyEquivalent:flags ? shown : @""];
        item.target = s;
        item.tag = command;
        item.keyEquivalentModifierMask = (flags & OF_SHIFT ? NSEventModifierFlagShift : 0) | (flags & OF_OPTION ? NSEventModifierFlagOption : 0)
            | (flags & OF_CONTROL ? NSEventModifierFlagControl : 0) | (flags & OF_APPLE ? NSEventModifierFlagCommand : 0);
        if (key && !flags) item.representedObject = shown;
    }
}
void of_tool(OFWindow *w, const uint8_t *symbol, int32_t symbol_length, const uint8_t *title, int32_t length, int32_t command) {
    @autoreleasepool {
        OFState *s = state(w);
        NSString *name = string(title, length);
        NSImage *image = [NSImage imageWithSystemSymbolName:string(symbol, symbol_length) accessibilityDescription:name];
        NSButton *button = image ? [NSButton buttonWithImage:image target:s action:@selector(press:)] : [NSButton buttonWithTitle:name target:s action:@selector(press:)];
        button.tag = command;
        button.toolTip = name;
        button.bezelStyle = NSBezelStyleTexturedRounded;
        [button setButtonType:NSButtonTypePushOnPushOff];
        [button setAccessibilityLabel:name];
        [button.widthAnchor constraintGreaterThanOrEqualToConstant:34].active = YES;
        [s->tools addArrangedSubview:button];
        [s->toolButtons addObject:button];
    }
}
void of_show(OFWindow *w) {
    @autoreleasepool {
        OFState *s = state(w);
        [NSApp finishLaunching];
        [s->window center];
        [s->window makeKeyAndOrderFront:nil];
        [s->window makeFirstResponder:s->canvas];
        [NSApp activateIgnoringOtherApps:YES];
        [s->window layoutIfNeeded];
    }
}
void of_wait(OFWindow *w, double seconds) {
    @autoreleasepool {
        OFState *s = state(w);
        NSDate *until = [NSDate dateWithTimeIntervalSinceNow:seconds];
        while (1) {
            NSEvent *event = [NSApp nextEventMatchingMask:NSEventMaskAny untilDate:s->events.count ? NSDate.distantPast : until inMode:NSDefaultRunLoopMode dequeue:YES];
            if (!event) break;
            [NSApp sendEvent:event];
            [NSApp updateWindows];
            until = NSDate.distantPast;
        }
    }
}
int32_t of_next(OFWindow *w, int32_t *kind, int32_t *code, int32_t *clicks, int32_t *flags, double *x, double *y, double *dx, double *dy) {
    @autoreleasepool {
        OFState *s = state(w);
        OFEvent *e = s->events.firstObject;
        if (!e) return 0;
        [s->events removeObjectAtIndex:0];
        *kind = e->kind; *code = e->code; *clicks = e->clicks; *flags = e->modifiers;
        *x = e->x; *y = e->y; *dx = e->dx; *dy = e->dy;
        s->taken = e->text;
        return 1;
    }
}
int32_t of_event_text(OFWindow *w, uint8_t *bytes, int32_t capacity) { @autoreleasepool { return give(state(w)->taken ?: @"", bytes, capacity); } }
double of_width(OFWindow *w) { return NSWidth(state(w)->canvas.bounds); }
double of_height(OFWindow *w) { return NSHeight(state(w)->canvas.bounds); }
void of_begin(OFWindow *w) { OFCanvas *c = state(w)->canvas; c->steps.length = 0; [c->labels removeAllObjects]; }
void of_step(OFWindow *w, int32_t kind, double x, double y, double a, double b, double c, double d, int32_t color) {
    OFStep step = {kind, color, -1, {x, y, a, b, c, d}};
    [state(w)->canvas->steps appendBytes:&step length:sizeof step];
}
void of_label(OFWindow *w, const uint8_t *bytes, int32_t length) {
    @autoreleasepool {
        OFCanvas *c = state(w)->canvas;
        if (c->steps.length < sizeof(OFStep)) return;
        OFStep *last = (OFStep *)((char *)c->steps.mutableBytes + c->steps.length) - 1;
        last->label = (int32_t)c->labels.count;
        [c->labels addObject:string(bytes, length)];
    }
}
void of_end(OFWindow *w) { state(w)->canvas.needsDisplay = YES; }
void of_set_field(OFWindow *w, int32_t which, const uint8_t *bytes, int32_t length, int32_t enabled) {
    @autoreleasepool {
        if (which < 0 || which >= OF_FIELD_COUNT) return;
        NSTextField *field = state(w)->fields[(NSUInteger)which];
        if (field.currentEditor && (field.identifier || which == OF_SEARCH || which == OF_SAMPLE)) return;
        NSString *text = string(bytes, length);
        if (![field.stringValue isEqual:text]) field.stringValue = text;
        if (field.enabled != (enabled != 0)) field.enabled = enabled != 0;
    }
}
void of_message(OFWindow *w, const uint8_t *bytes, int32_t length) {
    @autoreleasepool {
        NSTextField *label = state(w)->message;
        NSString *text = string(bytes, length);
        if ([label.stringValue isEqual:text]) return;
        label.stringValue = text;
        if (text.length) NSAccessibilityPostNotificationWithUserInfo(NSApp, NSAccessibilityAnnouncementRequestedNotification, @{NSAccessibilityAnnouncementKey: text});
    }
}
void of_title(OFWindow *w, const uint8_t *bytes, int32_t length, int32_t edited) {
    @autoreleasepool { NSWindow *window = state(w)->window; window.title = string(bytes, length); window.documentEdited = edited != 0; }
}
void of_axis_count(OFWindow *w, int32_t count) {
    @autoreleasepool {
        OFState *s = state(w);
        while (s->axes.arrangedSubviews.count > (NSUInteger)MAX(0, count)) [s->axes.arrangedSubviews.lastObject removeFromSuperview];
        while (s->axes.arrangedSubviews.count < (NSUInteger)MAX(0, count)) {
            OFSlider *slider = [OFSlider new];
            slider.tag = (NSInteger)s->axes.arrangedSubviews.count;
            slider.target = s;
            slider.action = @selector(slide:);
            slider.controlSize = NSControlSizeSmall;
            [slider.widthAnchor constraintLessThanOrEqualToConstant:150].active = YES;
            NSLayoutConstraint *least = [slider.widthAnchor constraintGreaterThanOrEqualToConstant:40];
            least.active = YES;
            NSLayoutConstraint *usual = [slider.widthAnchor constraintEqualToConstant:120];
            usual.priority = NSLayoutPriorityDefaultLow + 10;
            usual.active = YES;
            NSTextField *value = caption(@"");
            value.font = [NSFont monospacedDigitSystemFontOfSize:NSFont.smallSystemFontSize weight:NSFontWeightRegular];
            [value.widthAnchor constraintGreaterThanOrEqualToConstant:28].active = YES;
            NSTextField *name = caption(@"");
            [name setContentCompressionResistancePriority:200 forOrientation:NSLayoutConstraintOrientationHorizontal];
            NSStackView *row = [NSStackView stackViewWithViews:@[name, slider, value]];
            row.spacing = 6;
            [s->axes addArrangedSubview:row];
        }
    }
}
void of_axis(OFWindow *w, int32_t which, const uint8_t *name, int32_t length, double low, double value, double high) {
    @autoreleasepool {
        NSArray<NSView *> *rows = state(w)->axes.arrangedSubviews;
        if (which < 0 || (NSUInteger)which >= rows.count) return;
        NSArray<NSView *> *parts = ((NSStackView *)rows[(NSUInteger)which]).arrangedSubviews;
        NSString *title = string(name, length);
        ((NSTextField *)parts[0]).stringValue = title;
        NSSlider *slider = (NSSlider *)parts[1];
        slider.minValue = low; slider.maxValue = high; slider.doubleValue = value;
        slider.accessibilityLabel = title;
        ((NSTextField *)parts[2]).stringValue = [NSString stringWithFormat:@"%.0f", value];
    }
}
void of_select_tool(OFWindow *w, int32_t which) {
    NSArray<NSButton *> *buttons = state(w)->toolButtons;
    for (NSUInteger i = 0; i < buttons.count; ++i) buttons[i].state = (NSInteger)i == which ? NSControlStateValueOn : NSControlStateValueOff;
}
int32_t of_ask_file(OFWindow *w, int32_t kind, const uint8_t *name, int32_t name_length, uint8_t *bytes, int32_t capacity) {
    @autoreleasepool {
        NSSavePanel *panel;
        if (kind == 0) {
            NSOpenPanel *open = [NSOpenPanel openPanel];
            open.canChooseDirectories = YES;
            open.message = @"Choose a UFO, Designspace, TrueType, OpenType, Glyphs or Fontra file.";
            panel = open;
        } else if (kind == 5) {
            panel = [NSOpenPanel openPanel];
            panel.allowedContentTypes = @[UTTypeSVG];
        } else if (kind == 6) {
            panel = [NSOpenPanel openPanel];
            panel.allowedContentTypes = @[UTTypeImage];
        } else {
            panel = [NSSavePanel savePanel];
            NSString *extension = @[@"ufo", @"ttf", @"otf", @"svg"][(NSUInteger)MIN(3, kind - 1)];
            UTType *format = [UTType typeWithFilenameExtension:extension conformingToType:kind == 1 ? UTTypeDirectory : UTTypeData];
            if (format) panel.allowedContentTypes = @[format];
            panel.nameFieldStringValue = [string(name, name_length) stringByAppendingPathExtension:extension] ?: @"";
        }
        NSInteger result = [panel runModal];
        [state(w)->window makeKeyAndOrderFront:nil];
        return result == NSModalResponseOK && panel.URL ? give(panel.URL.path, bytes, capacity) : -1;
    }
}
int32_t of_ask(OFWindow *w, const uint8_t *title, int32_t title_length, const uint8_t *detail, int32_t detail_length,
    const uint8_t *first, int32_t first_length, const uint8_t *second, int32_t second_length, const uint8_t *third, int32_t third_length) {
    @autoreleasepool {
        NSAlert *alert = [NSAlert new];
        alert.messageText = string(title, title_length);
        alert.informativeText = string(detail, detail_length);
        for (NSString *name in @[string(first, first_length), string(second, second_length), string(third, third_length)]) {
            if (!name.length) continue;
            NSButton *button = [alert addButtonWithTitle:name];
            if ([name isEqual:@"Cancel"]) button.keyEquivalent = @"\033";
        }
        NSModalResponse result = [alert runModal];
        [state(w)->window makeKeyAndOrderFront:nil];
        return (int32_t)(result - NSAlertFirstButtonReturn);
    }
}
int32_t of_edit_text(OFWindow *w, const uint8_t *title, int32_t title_length, const uint8_t *detail, int32_t detail_length,
    const uint8_t *text, int32_t length) {
    @autoreleasepool {
        OFState *s = state(w);
        NSWindow *panel = [[NSWindow alloc] initWithContentRect:NSMakeRect(0, 0, 680, 560) styleMask:NSWindowStyleMaskTitled | NSWindowStyleMaskResizable
            backing:NSBackingStoreBuffered defer:YES];
        panel.releasedWhenClosed = NO;
        panel.title = string(title, title_length);
        panel.contentMinSize = NSMakeSize(420, 300);
        NSScrollView *scroll = [NSTextView scrollableTextView];
        NSTextView *view = scroll.documentView;
        view.richText = NO;
        view.allowsUndo = YES;
        view.usesFindBar = YES;
        view.incrementalSearchingEnabled = YES;
        view.automaticQuoteSubstitutionEnabled = NO;
        view.automaticDashSubstitutionEnabled = NO;
        view.automaticTextReplacementEnabled = NO;
        view.automaticSpellingCorrectionEnabled = NO;
        view.font = [NSFont monospacedSystemFontOfSize:12 weight:NSFontWeightRegular];
        view.textColor = NSColor.textColor;
        view.textContainerInset = NSMakeSize(4, 6);
        /* The columns keep their order even where a line starts with an Arabic letter. */
        NSMutableParagraphStyle *lines = [NSMutableParagraphStyle new];
        lines.baseWritingDirection = NSWritingDirectionLeftToRight;
        view.defaultParagraphStyle = lines;
        view.typingAttributes = @{NSFontAttributeName: view.font, NSForegroundColorAttributeName: NSColor.textColor, NSParagraphStyleAttributeName: lines};
        view.string = string(text, length);
        view.baseWritingDirection = NSWritingDirectionLeftToRight;
        view.accessibilityLabel = panel.title;
        NSTextField *note = [NSTextField wrappingLabelWithString:string(detail, detail_length)];
        note.textColor = NSColor.secondaryLabelColor;
        [note setContentCompressionResistancePriority:1 forOrientation:NSLayoutConstraintOrientationHorizontal];
        NSButton *apply = [NSButton buttonWithTitle:@"Apply" target:s action:@selector(finish:)];
        apply.tag = 1;
        apply.keyEquivalent = @"\r";
        apply.keyEquivalentModifierMask = NSEventModifierFlagCommand;
        apply.toolTip = @"Command-Return";
        NSButton *cancel = [NSButton buttonWithTitle:@"Cancel" target:s action:@selector(finish:)];
        cancel.keyEquivalent = @"\033";
        NSButton *search = [NSButton buttonWithTitle:@"Find" target:view action:@selector(performTextFinderAction:)];
        search.tag = NSTextFinderActionShowFindInterface;
        search.keyEquivalent = @"f";
        search.keyEquivalentModifierMask = NSEventModifierFlagCommand;
        NSView *content = panel.contentView;
        for (NSView *part in @[note, scroll, search, cancel, apply]) { part.translatesAutoresizingMaskIntoConstraints = NO; [content addSubview:part]; }
        [NSLayoutConstraint activateConstraints:@[
            [note.topAnchor constraintEqualToAnchor:content.topAnchor constant:14],
            [note.leadingAnchor constraintEqualToAnchor:content.leadingAnchor constant:16],
            [note.trailingAnchor constraintEqualToAnchor:content.trailingAnchor constant:-16],
            [scroll.topAnchor constraintEqualToAnchor:note.bottomAnchor constant:12],
            [scroll.leadingAnchor constraintEqualToAnchor:content.leadingAnchor],
            [scroll.trailingAnchor constraintEqualToAnchor:content.trailingAnchor],
            [search.topAnchor constraintEqualToAnchor:scroll.bottomAnchor constant:12],
            [search.leadingAnchor constraintEqualToAnchor:content.leadingAnchor constant:16],
            [search.bottomAnchor constraintEqualToAnchor:content.bottomAnchor constant:-14],
            [apply.centerYAnchor constraintEqualToAnchor:search.centerYAnchor],
            [apply.trailingAnchor constraintEqualToAnchor:content.trailingAnchor constant:-16],
            [cancel.centerYAnchor constraintEqualToAnchor:search.centerYAnchor],
            [cancel.trailingAnchor constraintEqualToAnchor:apply.leadingAnchor constant:-10]]];
        [panel makeFirstResponder:view];
        [panel center];
        s->panel = panel;
        s->writing = view;
        s->unedited = [view.string copy];
        s->finished = s->applied = NO;
        /* Tests keep everything hidden, and a modal window would appear. */
        if (s->window.visible) [NSApp runModalForWindow:panel];
        else while (!s->finished) [NSRunLoop.currentRunLoop runMode:NSDefaultRunLoopMode beforeDate:[NSDate dateWithTimeIntervalSinceNow:0.05]];
        s->panel = nil;
        s->writing = nil;
        s->edited = [view.string copy];
        [panel orderOut:nil];
        [s->window makeKeyWindow];
        return s->applied;
    }
}
int32_t of_edited_length(OFWindow *w) { return (int32_t)MIN((NSUInteger)INT32_MAX, [state(w)->edited lengthOfBytesUsingEncoding:NSUTF8StringEncoding]); }
int32_t of_edited(OFWindow *w, uint8_t *bytes, int32_t capacity) { return give(state(w)->edited ?: @"", bytes, capacity); }
int32_t of_read_picture(const uint8_t *path, int32_t length, int32_t most, int32_t *width, int32_t *height, uint8_t *gray, int32_t capacity) {
    @autoreleasepool {
        CGImageSourceRef source = CGImageSourceCreateWithURL((__bridge CFURLRef)[NSURL fileURLWithPath:string(path, length)], NULL);
        if (!source) return -1;
        CGImageRef image = CGImageSourceCreateThumbnailAtIndex(source, 0, (__bridge CFDictionaryRef)@{
            (id)kCGImageSourceCreateThumbnailFromImageAlways: @YES, (id)kCGImageSourceCreateThumbnailWithTransform: @YES,
            (id)kCGImageSourceThumbnailMaxPixelSize: @(most)});
        CFRelease(source);
        if (!image) return -1;
        size_t wide = CGImageGetWidth(image), high = CGImageGetHeight(image);
        int32_t result = -1;
        if (wide && high && wide <= (size_t)most && high <= (size_t)most) {
            *width = (int32_t)wide;
            *height = (int32_t)high;
            if (!gray) result = 0;
            else if ((size_t)capacity >= wide * high) {
                CGColorSpaceRef space = CGColorSpaceCreateWithName(kCGColorSpaceGenericGrayGamma2_2);
                CGContextRef context = CGBitmapContextCreate(gray, wide, high, 8, wide, space, (uint32_t)kCGImageAlphaNone);
                CGColorSpaceRelease(space);
                if (context) {
                    CGContextSetGrayFillColor(context, 1, 1);
                    CGContextFillRect(context, CGRectMake(0, 0, wide, high));
                    CGContextDrawImage(context, CGRectMake(0, 0, wide, high), image);
                    CGContextRelease(context);
                    result = 0;
                }
            }
        }
        CGImageRelease(image);
        return result;
    }
}
int32_t of_image_size(const uint8_t *path, int32_t length, int32_t *width, int32_t *height) {
    @autoreleasepool {
        CGImageSourceRef source = CGImageSourceCreateWithURL((__bridge CFURLRef)[NSURL fileURLWithPath:string(path, length)], NULL);
        if (!source) return -1;
        CGImageRef image = CGImageSourceCreateImageAtIndex(source, 0, NULL);
        CFRelease(source);
        if (!image) return -1;
        *width = (int32_t)CGImageGetWidth(image);
        *height = (int32_t)CGImageGetHeight(image);
        CGImageRelease(image);
        return 0;
    }
}
int32_t of_convert_image(const uint8_t *from, int32_t from_length, const uint8_t *to, int32_t to_length, int32_t most) {
    @autoreleasepool {
        CGImageSourceRef source = CGImageSourceCreateWithURL((__bridge CFURLRef)[NSURL fileURLWithPath:string(from, from_length)], NULL);
        if (!source) return -1;
        CGImageRef image = CGImageSourceCreateThumbnailAtIndex(source, 0, (__bridge CFDictionaryRef)@{
            (id)kCGImageSourceCreateThumbnailFromImageAlways: @YES, (id)kCGImageSourceCreateThumbnailWithTransform: @YES,
            (id)kCGImageSourceThumbnailMaxPixelSize: @(most)});
        CFRelease(source);
        if (!image) return -1;
        CGImageDestinationRef target = CGImageDestinationCreateWithURL((__bridge CFURLRef)[NSURL fileURLWithPath:string(to, to_length)],
            (__bridge CFStringRef)UTTypePNG.identifier, 1, NULL);
        BOOL done = NO;
        if (target) {
            CGImageDestinationAddImage(target, image, NULL);
            done = CGImageDestinationFinalize(target);
            CFRelease(target);
        }
        CGImageRelease(image);
        return done ? 0 : -1;
    }
}
int32_t of_snapshot(OFWindow *w, const uint8_t *path, int32_t length, double width, double height, int32_t dark) {
    @autoreleasepool {
        if (!(width >= 1 && height >= 1 && width <= 8192 && height <= 8192)) return -1;
        OFCanvas *source = state(w)->canvas, *canvas = [[OFCanvas alloc] initWithFrame:NSMakeRect(0, 0, width, height)];
        canvas->steps = source->steps;
        canvas->labels = source->labels;
        size_t wide = (size_t)width * 2, high = (size_t)height * 2;
        CGColorSpaceRef space = CGColorSpaceCreateWithName(kCGColorSpaceSRGB);
        CGContextRef context = CGBitmapContextCreate(NULL, wide, high, 8, 0, space, (uint32_t)kCGImageAlphaPremultipliedLast);
        CGColorSpaceRelease(space);
        if (!context) return -1;
        CGContextTranslateCTM(context, 0, high);
        CGContextScaleCTM(context, 2, -2);
        NSGraphicsContext *before = NSGraphicsContext.currentContext;
        NSGraphicsContext.currentContext = [NSGraphicsContext graphicsContextWithCGContext:context flipped:YES];
        [[NSAppearance appearanceNamed:dark ? NSAppearanceNameDarkAqua : NSAppearanceNameAqua] performAsCurrentDrawingAppearance:^{ [canvas paint]; }];
        NSGraphicsContext.currentContext = before;
        CGImageRef image = CGBitmapContextCreateImage(context);
        CGContextRelease(context);
        if (!image) return -1;
        CGImageDestinationRef out = CGImageDestinationCreateWithURL((__bridge CFURLRef)[NSURL fileURLWithPath:string(path, length)], (__bridge CFStringRef)UTTypePNG.identifier, 1, NULL);
        BOOL good = NO;
        if (out) { CGImageDestinationAddImage(out, image, NULL); good = CGImageDestinationFinalize(out); CFRelease(out); }
        CGImageRelease(image);
        return good ? 0 : -1;
    }
}
