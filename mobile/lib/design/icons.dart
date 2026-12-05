import 'package:flutter/widgets.dart';

import 'svg_path.dart';
import 'tokens.dart';

/// One shape of an icon on the 24-unit grid.
sealed class IconShape {
  const IconShape();
  Path build();
  bool get filled => false;
}

class _P extends IconShape {
  const _P(this.d);
  final String d;
  @override
  Path build() => parseSvgPath(d);
}

class _C extends IconShape {
  const _C(this.cx, this.cy, this.r);
  final double cx, cy, r;
  @override
  Path build() => circlePath(cx, cy, r);
}

/// A filled dot (the only fill the icon rules allow besides the "auto" half-disc).
class _Dot extends IconShape {
  const _Dot(this.cx, this.cy);
  final double cx, cy;
  @override
  Path build() => circlePath(cx, cy, 1.15);
  @override
  bool get filled => true;
}

class _R extends IconShape {
  const _R(this.x, this.y, this.w, this.h);
  final double x, y, w, h;
  @override
  Path build() => roundedRectPath(x, y, w, h, AdvisuIconMetrics.cornerRadius);
}

/// adviSU icon set, ported shape-for-shape from the web set (frontend/src/components/icons).
///
/// Rules (tokens.json `icon`): 24-unit grid, 20-unit live area, 1.75 stroke, round caps and joins,
/// no fills except dots, 2.5 corner radius; curves echo the logo. Sizes 16 / 20 / 24 only.
@immutable
class AdvisuIconData {
  const AdvisuIconData(this.name, this.shapes);
  final String name;
  final List<IconShape> shapes;
}

abstract final class AdvisuIcons {
  static const _bubble = _P('M5 20V7a2.5 2.5 0 0 1 2.5-2.5h10A2.5 2.5 0 0 1 20 7v6.5a2.5 2.5 0 0 1-2.5 2.5H9.2Z');
  static const _shield = _P('M12 3.5 19 6v5.5c0 4.4-2.9 7.8-7 9-4.1-1.2-7-4.6-7-9V6Z');
  static const _ring = _C(12, 12, 8.5);

  // Navigation
  static const chat = AdvisuIconData('Chat', [_bubble, _P('M9 9h7M9 12h4')]);
  static const calendar = AdvisuIconData('Calendar', [
    _R(3.5, 5, 17, 15),
    _P('M3.5 9.5h17M8 3v3.5M16 3v3.5'),
    _P('M7.5 13.25h2M11 13.25h2M14.5 13.25h2M7.5 16.5h2M11 16.5h2'),
  ]);
  static const book = AdvisuIconData('Book', [
    _P('M12 7C10 5.4 7 4.8 3.5 5.3v13c3.5-.5 6.5.1 8.5 1.7 2-1.6 5-2.2 8.5-1.7v-13C17 4.8 14 5.4 12 7Z'),
    _P('M12 7v13'),
  ]);
  static const cap = AdvisuIconData('Cap', [
    _P('M2.5 9.5 12 5.25l9.5 4.25L12 13.75Z'),
    _P('M6.5 11.5v4.25c1.5 1.6 3.4 2.5 5.5 2.5s4-.9 5.5-2.5V11.5'),
    _P('M21.5 9.5v4.75'),
  ]);
  static const signOut = AdvisuIconData('SignOut', [
    _P('M13.5 4.5h3.5A2.5 2.5 0 0 1 19.5 7v10a2.5 2.5 0 0 1-2.5 2.5h-3.5'),
    _P('M9 8 5 12l4 4M5 12h10'),
  ]);
  static const globe = AdvisuIconData('Globe', [
    _ring,
    _P('M3.5 12h17M12 3.5c2.3 2.4 3.5 5.2 3.5 8.5s-1.2 6.1-3.5 8.5c-2.3-2.4-3.5-5.2-3.5-8.5s1.2-6.1 3.5-8.5Z'),
  ]);
  static const sun = AdvisuIconData('Sun', [
    _C(12, 12, 3.75),
    _P('M12 3v1.75M12 19.25V21M3 12h1.75M19.25 12H21M5.6 5.6l1.25 1.25M17.15 17.15l1.25 1.25M5.6 18.4l1.25-1.25M17.15 6.85l1.25-1.25'),
  ]);
  static const moon = AdvisuIconData('Moon', [_P('M19.5 14.6A7.6 7.6 0 0 1 9.4 4.5a7.6 7.6 0 1 0 10.1 10.1Z')]);

  // Directions and actions
  static const arrowRight = AdvisuIconData('ArrowRight', [_P('M5 12h14M13 6l6 6-6 6')]);
  static const arrowUp = AdvisuIconData('ArrowUp', [_P('M12 19V5M6 11l6-6 6 6')]);
  static const arrowUpRight = AdvisuIconData('ArrowUpRight', [_P('M7 17 17 7M8.5 7H17v8.5')]);
  static const chevronDown = AdvisuIconData('ChevronDown', [_P('m6.5 9.5 5.5 5.5 5.5-5.5')]);
  static const plus = AdvisuIconData('Plus', [_P('M12 5v14M5 12h14')]);
  static const minus = AdvisuIconData('Minus', [_P('M6 12h12')]);
  static const stop = AdvisuIconData('Stop', [_R(7, 7, 10, 10)]);
  static const close = AdvisuIconData('Close', [_P('M6.5 6.5l11 11M17.5 6.5l-11 11')]);
  static const check = AdvisuIconData('Check', [_P('m5 12.5 4.5 4.5L19 7.5')]);
  static const newChat = AdvisuIconData('NewChat', [_bubble, _P('M12.5 7.5v5M10 10h5')]);
  static const paperclip = AdvisuIconData('Paperclip', [
    _P('m19.5 11.5-7.4 7.4a4.75 4.75 0 0 1-6.7-6.7l7.6-7.6a3.15 3.15 0 0 1 4.45 4.45l-7.6 7.6a1.6 1.6 0 0 1-2.25-2.25l7-7'),
  ]);
  static const copy = AdvisuIconData('Copy', [
    _R(8.5, 8.5, 11, 11),
    _P('M15.5 8.5V7a2.5 2.5 0 0 0-2.5-2.5H7A2.5 2.5 0 0 0 4.5 7v6A2.5 2.5 0 0 0 7 15.5h1.5'),
  ]);
  static const search = AdvisuIconData('Search', [_C(10.75, 10.75, 6.25), _P('m15.5 15.5 4.5 4.5')]);
  static const reset = AdvisuIconData('Reset', [_P('M4.75 12a7.25 7.25 0 1 0 2.4-5.4M4.75 4.5v4h4')]);
  static const eye = AdvisuIconData('Eye', [
    _P('M2.75 12C4.6 8 8 5.75 12 5.75S19.4 8 21.25 12C19.4 16 16 18.25 12 18.25S4.6 16 2.75 12Z'),
    _C(12, 12, 2.75),
  ]);
  static const eyeOff = AdvisuIconData('EyeOff', [
    _P('M9.9 6A9.6 9.6 0 0 1 12 5.75c4 0 7.4 2.25 9.25 6.25a11.4 11.4 0 0 1-2.4 3.4M6.4 7.6A11.3 11.3 0 0 0 2.75 12C4.6 16 8 18.25 12 18.25c1.8 0 3.4-.45 4.8-1.25M10.1 10.1a2.75 2.75 0 0 0 3.8 3.8M4 4l16 16'),
  ]);

  // Objects and status
  static const user = AdvisuIconData('User', [
    _C(12, 8.5, 3.75),
    _P('M5 19.5c1.3-3 3.9-4.5 7-4.5s5.7 1.5 7 4.5'),
  ]);
  static const key = AdvisuIconData('Key', [
    _C(8, 15, 3.75),
    _P('M10.7 12.3 19 4M15.5 7.5l2.5 2.5M13.5 9.5l2 2'),
  ]);
  static const shieldCheck = AdvisuIconData('ShieldCheck', [_shield, _P('m9 12 2.2 2.2L15.2 10')]);
  static const listCheck = AdvisuIconData('ListCheck', [
    _P('m4 7 1.75 1.75L9 5.5M4 15l1.75 1.75L9 13.5M12.5 7.5H20M12.5 15.5H20'),
  ]);
  static const trend = AdvisuIconData('Trend', [_P('m3.5 17 6-6 3.5 3.5 7.5-7.5M15 7h5.5v5.5')]);
  static const audit = AdvisuIconData('Audit', [_R(5, 4.5, 14, 16), _P('M9 3.5h6v2.75H9ZM9 13l2 2 4-4')]);
  static const inbox = AdvisuIconData('Inbox', [
    _P('M4 13.5 6.3 6a2 2 0 0 1 1.9-1.5h7.6a2 2 0 0 1 1.9 1.5l2.3 7.5V18a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2Z'),
    _P('M4 13.5h4.5l1 2h5l1-2H20'),
  ]);
  static const file = AdvisuIconData('File', [
    _P('M14 3.5H7.5a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h9a2 2 0 0 0 2-2V8Z'),
    _P('M14 3.5V8h4.5M9 13h6M9 16.5h4'),
  ]);
  static const alert = AdvisuIconData('Alert', [
    _P('M10.3 4.75a2 2 0 0 1 3.4 0l7 12a2 2 0 0 1-1.7 3H5a2 2 0 0 1-1.7-3Z'),
    _P('M12 9.5v4'),
    _Dot(12, 16.75),
  ]);
  static const info = AdvisuIconData('Info', [_ring, _P('M12 11v5'), _Dot(12, 7.9)]);
  static const clock = AdvisuIconData('Clock', [_ring, _P('M12 7.5V12l3 2')]);
  static const history = AdvisuIconData('History', [_P('M4.75 12a7.25 7.25 0 1 0 2.4-5.4M4.75 4.5v4h4'), _P('M12 8.5V12l2.5 1.75')]);
  static const spark = AdvisuIconData('Spark', [
    _P('M12 3.5c.6 4.3 2.2 6.1 6.5 6.75-4.3.65-5.9 2.45-6.5 6.75-.6-4.3-2.2-6.1-6.5-6.75 4.3-.65 5.9-2.45 6.5-6.75ZM18.5 15.5c.25 1.6.9 2.25 2.5 2.5-1.6.25-2.25.9-2.5 2.5-.25-1.6-.9-2.25-2.5-2.5 1.6-.25 2.25-.9 2.5-2.5Z'),
  ]);
  static const server = AdvisuIconData('Server', [
    _R(4, 4.5, 16, 6.5),
    _R(4, 13, 16, 6.5),
    _Dot(7.75, 7.75),
    _Dot(7.75, 16.25),
  ]);

  /// Every icon, for the gallery test.
  static const all = [
    chat, calendar, book, cap, signOut, globe, sun, moon, arrowRight, arrowUp, arrowUpRight,
    chevronDown, plus, minus, stop, close, check, newChat, paperclip, copy, search, reset, eye, eyeOff, user, key,
    shieldCheck, listCheck, trend, audit, inbox, file, alert, info, clock, history, spark, server,
  ];
}

/// Draws an [AdvisuIconData] in the ambient [IconTheme] colour, so it drops into any Material
/// slot that takes an `Icon` (navigation bars, buttons, list tiles).
class AdvisuIcon extends StatelessWidget {
  const AdvisuIcon(this.icon, {super.key, this.size, this.color, this.semanticLabel, this.strokeWidth});

  final AdvisuIconData icon;
  final double? size;
  final Color? color;
  final double? strokeWidth;

  /// Omit for decorative icons (the default), which are hidden from assistive technology.
  final String? semanticLabel;

  @override
  Widget build(BuildContext context) {
    final theme = IconTheme.of(context);
    final dimension = size ?? theme.size ?? AdvisuIconMetrics.sizeLg;
    final paint = color ?? theme.color ?? const Color(0xFF000000);
    final opacity = theme.opacity ?? 1;
    final glyph = SizedBox.square(
      dimension: dimension,
      child: CustomPaint(
        painter: _IconPainter(
          icon,
          opacity == 1 ? paint : paint.withValues(alpha: paint.a * opacity),
          strokeWidth ?? AdvisuIconMetrics.stroke,
        ),
      ),
    );
    // Like Icon: keeps its size when a slot imposes a larger minimum (input prefixes, 48-dp
    // buttons) and centres itself in it.
    final centred = Center(widthFactor: 1, heightFactor: 1, child: glyph);
    if (semanticLabel == null) return ExcludeSemantics(child: centred);
    return Semantics(label: semanticLabel, image: true, child: centred);
  }
}

final Map<IconShape, Path> _cache = {};

class _IconPainter extends CustomPainter {
  _IconPainter(this.icon, this.color, this.strokeWidth);
  final AdvisuIconData icon;
  final Color color;
  final double strokeWidth;

  @override
  void paint(Canvas canvas, Size size) {
    canvas.scale(size.width / AdvisuIconMetrics.grid);
    final stroke = Paint()
      ..color = color
      ..style = PaintingStyle.stroke
      ..strokeWidth = strokeWidth
      ..strokeCap = StrokeCap.round
      ..strokeJoin = StrokeJoin.round
      ..isAntiAlias = true;
    final fill = Paint()
      ..color = color
      ..style = PaintingStyle.fill;
    for (final shape in icon.shapes) {
      final path = _cache.putIfAbsent(shape, shape.build);
      canvas.drawPath(path, shape.filled ? fill : stroke);
    }
  }

  @override
  bool shouldRepaint(_IconPainter old) =>
      old.icon != icon || old.color != color || old.strokeWidth != strokeWidth;
}
