import 'dart:math' as math;
import 'dart:ui';

/// Parses SVG path data (`d`) into a [Path], so the brand mark and icon set use the exact
/// strings of the web components (frontend/src/components/brand/Logo.tsx and icons/index.tsx).
///
/// Supports M L H V C S Q T A Z in absolute and relative form, implicit repeats and compact
/// numbers such as `.55.1` or `-2.5-2.5`.
Path parseSvgPath(String data) {
  final path = Path();
  final scanner = _Scanner(data);
  var current = Offset.zero;
  var start = Offset.zero;
  Offset? lastCubic;
  Offset? lastQuad;
  String? command;

  while (true) {
    scanner.skipSeparators();
    if (scanner.done) break;
    if (scanner.atCommand) {
      command = scanner.readCommand();
    } else if (command == null) {
      throw FormatException('Path data must start with a command', data);
    }
    final cmd = command;
    final relative = cmd == cmd.toLowerCase();
    Offset point(double x, double y) => relative ? current + Offset(x, y) : Offset(x, y);

    switch (cmd.toUpperCase()) {
      case 'M':
        current = point(scanner.number(), scanner.number());
        start = current;
        path.moveTo(current.dx, current.dy);
        // Further pairs after a moveto are implicit linetos.
        command = relative ? 'l' : 'L';
        lastCubic = lastQuad = null;
      case 'L':
        current = point(scanner.number(), scanner.number());
        path.lineTo(current.dx, current.dy);
        lastCubic = lastQuad = null;
      case 'H':
        final x = scanner.number();
        current = Offset(relative ? current.dx + x : x, current.dy);
        path.lineTo(current.dx, current.dy);
        lastCubic = lastQuad = null;
      case 'V':
        final y = scanner.number();
        current = Offset(current.dx, relative ? current.dy + y : y);
        path.lineTo(current.dx, current.dy);
        lastCubic = lastQuad = null;
      case 'C':
        final c1 = point(scanner.number(), scanner.number());
        final c2 = point(scanner.number(), scanner.number());
        final end = point(scanner.number(), scanner.number());
        path.cubicTo(c1.dx, c1.dy, c2.dx, c2.dy, end.dx, end.dy);
        lastCubic = c2;
        lastQuad = null;
        current = end;
      case 'S':
        final c1 = lastCubic == null ? current : current * 2 - lastCubic;
        final c2 = point(scanner.number(), scanner.number());
        final end = point(scanner.number(), scanner.number());
        path.cubicTo(c1.dx, c1.dy, c2.dx, c2.dy, end.dx, end.dy);
        lastCubic = c2;
        lastQuad = null;
        current = end;
      case 'Q':
        final c = point(scanner.number(), scanner.number());
        final end = point(scanner.number(), scanner.number());
        path.quadraticBezierTo(c.dx, c.dy, end.dx, end.dy);
        lastQuad = c;
        lastCubic = null;
        current = end;
      case 'T':
        final c = lastQuad == null ? current : current * 2 - lastQuad;
        final end = point(scanner.number(), scanner.number());
        path.quadraticBezierTo(c.dx, c.dy, end.dx, end.dy);
        lastQuad = c;
        lastCubic = null;
        current = end;
      case 'A':
        final rx = scanner.number().abs();
        final ry = scanner.number().abs();
        final rotation = scanner.number();
        final largeArc = scanner.flag();
        final sweep = scanner.flag();
        final end = point(scanner.number(), scanner.number());
        if (rx == 0 || ry == 0) {
          path.lineTo(end.dx, end.dy);
        } else {
          path.arcToPoint(
            end,
            radius: Radius.elliptical(rx, ry),
            rotation: rotation,
            largeArc: largeArc,
            clockwise: sweep,
          );
        }
        current = end;
        lastCubic = lastQuad = null;
      case 'Z':
        path.close();
        current = start;
        lastCubic = lastQuad = null;
        command = null;
      default:
        throw FormatException('Unsupported path command $cmd', data);
    }
  }
  return path;
}

/// A circle as a path (used for the mark's tassel bead and icon circles).
Path circlePath(double cx, double cy, double r) =>
    Path()..addOval(Rect.fromCircle(center: Offset(cx, cy), radius: r));

/// A rounded rectangle as a path.
Path roundedRectPath(double x, double y, double w, double h, double r) => Path()
  ..addRRect(RRect.fromRectAndRadius(Rect.fromLTWH(x, y, w, h), Radius.circular(math.min(r, math.min(w, h) / 2))));

class _Scanner {
  _Scanner(this.source);
  final String source;
  int index = 0;

  bool get done => index >= source.length;

  static final _commands = RegExp(r'[MmLlHhVvCcSsQqTtAaZz]');

  bool get atCommand => !done && _commands.hasMatch(source[index]);

  void skipSeparators() {
    while (!done) {
      final ch = source[index];
      if (ch == ' ' || ch == ',' || ch == '\n' || ch == '\t' || ch == '\r') {
        index++;
      } else {
        break;
      }
    }
  }

  String readCommand() => source[index++];

  bool flag() {
    skipSeparators();
    final ch = source[index++];
    if (ch != '0' && ch != '1') throw FormatException('Bad arc flag', source, index - 1);
    return ch == '1';
  }

  double number() {
    skipSeparators();
    final begin = index;
    if (!done && (source[index] == '-' || source[index] == '+')) index++;
    var seenDot = false;
    var seenExp = false;
    while (!done) {
      final ch = source[index];
      final code = ch.codeUnitAt(0);
      if (code >= 48 && code <= 57) {
        index++;
      } else if (ch == '.' && !seenDot && !seenExp) {
        seenDot = true;
        index++;
      } else if ((ch == 'e' || ch == 'E') && !seenExp) {
        seenExp = true;
        index++;
        if (!done && (source[index] == '-' || source[index] == '+')) index++;
      } else {
        break;
      }
    }
    if (begin == index) throw FormatException('Expected a number', source, index);
    return double.parse(source.substring(begin, index));
  }
}
