// Generates lib/design/tokens.dart from the platform-neutral design tokens.
//
//   dart run tool/gen_tokens.dart            # from mobile/
//   dart run tool/gen_tokens.dart --check    # exit 1 if the checked-in file is stale
//
// The source of truth is frontend/src/design/tokens.json (read-only for the mobile client).
// The web app turns the same file into CSS custom properties (frontend/src/design/tokens.ts);
// this script turns it into Dart constants, so neither platform keeps a hand-copied palette.
import 'dart:convert';
import 'dart:io';

const defaultSource = '../frontend/src/design/tokens.json';
const defaultOutput = 'lib/design/tokens.dart';

Future<void> main(List<String> args) async {
  final check = args.contains('--check');
  final positional = args.where((arg) => !arg.startsWith('--')).toList();
  final source = File(positional.isNotEmpty ? positional[0] : defaultSource);
  final output = File(positional.length > 1 ? positional[1] : defaultOutput);
  final json = jsonDecode(await source.readAsString()) as Map<String, dynamic>;
  final generated = generateTokens(json);
  if (check) {
    final current = output.existsSync() ? output.readAsStringSync() : '';
    if (current != generated) {
      stderr.writeln('${output.path} is stale; run `dart run tool/gen_tokens.dart`.');
      exitCode = 1;
    } else {
      stdout.writeln('${output.path} is up to date (tokens ${json['version']}).');
    }
    return;
  }
  await output.parent.create(recursive: true);
  await output.writeAsString(generated);
  stdout.writeln('Wrote ${output.path} from ${source.path} (tokens ${json['version']}).');
}

/// Pure function so a test can regenerate in memory and compare with the checked-in file.
String generateTokens(Map<String, dynamic> tokens) {
  final out = StringBuffer()
    ..writeln('// GENERATED FILE - DO NOT EDIT BY HAND.')
    ..writeln('// Source: frontend/src/design/tokens.json (version ${tokens['version']}).')
    ..writeln('// Regenerate from mobile/: dart run tool/gen_tokens.dart')
    ..writeln('// ignore_for_file: constant_identifier_names')
    ..writeln()
    ..writeln("import 'package:flutter/widgets.dart';")
    ..writeln()
    ..writeln("const String tokensVersion = '${tokens['version']}';")
    ..writeln();

  final color = tokens['color'] as Map<String, dynamic>;
  _palette(out, color['palette'] as Map<String, dynamic>);
  _semantic(out, color['light'] as Map<String, dynamic>, color['dark'] as Map<String, dynamic>);
  _flatColors(out, 'AdvisuInverse',
      'The mark and type on the night tile, identical in both themes.',
      _withoutMeta(color['inverse'] as Map<String, dynamic>));
  _categorical(out, color['categorical'] as Map<String, dynamic>);
  _type(out, tokens['font'] as Map<String, dynamic>, tokens['type'] as Map<String, dynamic>);
  _numbers(out, 'AdvisuSpace', _withoutMeta(tokens['space'] as Map<String, dynamic>),
      doc: '4 px base, 8 px rhythm. Even steps for layout; 1 and 3 only inside components.',
      prefix: 's');
  _numbers(out, 'AdvisuRadius', tokens['radius'] as Map<String, dynamic>);
  _numbers(out, 'AdvisuBorder', tokens['border'] as Map<String, dynamic>);
  _shadows(out, tokens['shadow'] as Map<String, dynamic>);
  _motion(out, tokens['motion'] as Map<String, dynamic>);
  _layout(out, tokens['layout'] as Map<String, dynamic>);
  _numbers(out, 'AdvisuIconMetrics', {
    for (final entry in (tokens['icon'] as Map<String, dynamic>).entries)
      if (entry.value is num) entry.key: entry.value,
    for (final entry in ((tokens['icon'] as Map)['sizes'] as Map<String, dynamic>).entries)
      'size${_pascal(entry.key)}': entry.value,
  });
  return '${out.toString().trimRight()}\n';
}

// ── helpers ────────────────────────────────────────────────────────────────────────────────

Map<String, dynamic> _withoutMeta(Map<String, dynamic> map) =>
    {for (final e in map.entries) if (!e.key.startsWith(r'$')) e.key: e.value};

String _camel(String key) {
  final parts = key.split(RegExp(r'[-_ ]'));
  return parts.first + parts.skip(1).map(_pascal).join();
}

String _pascal(String key) => key.isEmpty ? key : key[0].toUpperCase() + key.substring(1);

/// `#RRGGBB` or `#RRGGBBAA` → `Color(0xAARRGGBB)`.
String _color(String hex) {
  final value = hex.replaceFirst('#', '').toUpperCase();
  if (value.length == 6) return 'Color(0xFF$value)';
  if (value.length == 8) return 'Color(0x${value.substring(6)}${value.substring(0, 6)})';
  throw FormatException('Unsupported colour $hex');
}

String _num(num value) {
  if (value is int || value == value.roundToDouble()) return '${value.toInt()}.0';
  return '$value';
}

/// Space keys like `0.5` become `s0Half`; plain keys keep their name.
String _numberKey(String key, String prefix) {
  final half = key.endsWith('.5');
  final base = half ? key.substring(0, key.length - 2) : key;
  final name = RegExp(r'^\d').hasMatch(base) ? '$prefix$base' : _camel(base);
  return half ? '${name}Half' : name;
}

void _numbers(
  StringBuffer out,
  String name,
  Map<String, dynamic> values, {
  String? doc,
  String prefix = 'v',
}) {
  if (doc != null) out.writeln('/// $doc');
  out.writeln('abstract final class $name {');
  values.forEach((key, value) {
    if (value is num) {
      out.writeln('  static const double ${_numberKey(key, prefix)} = ${_num(value)};');
    }
  });
  out
    ..writeln('}')
    ..writeln();
}

void _palette(StringBuffer out, Map<String, dynamic> palette) {
  out
    ..writeln('/// Raw brand ramps. Prefer the semantic [AdvisuColors] roles in widgets.')
    ..writeln('abstract final class AdvisuPalette {');
  palette.forEach((ramp, steps) {
    (steps as Map<String, dynamic>).forEach((step, hex) {
      out.writeln('  static const Color $ramp$step = ${_color(hex as String)};');
    });
  });
  out
    ..writeln('}')
    ..writeln();
}

void _semantic(StringBuffer out, Map<String, dynamic> light, Map<String, dynamic> dark) {
  final keys = light.keys.toList();
  if (keys.toSet().difference(dark.keys.toSet()).isNotEmpty ||
      dark.keys.toSet().difference(keys.toSet()).isNotEmpty) {
    throw const FormatException('Light and dark semantic colours must share keys.');
  }
  out
    ..writeln('/// Semantic colour roles. One instance per theme; read through `context.advisu`.')
    ..writeln('@immutable')
    ..writeln('class AdvisuColors {')
    ..writeln('  const AdvisuColors({');
  for (final key in keys) {
    out.writeln('    required this.${_camel(key)},');
  }
  out.writeln('  });');
  for (final key in keys) {
    out.writeln('  final Color ${_camel(key)};');
  }
  for (final (name, map) in [('light', light), ('dark', dark)]) {
    out
      ..writeln()
      ..writeln('  static const $name = AdvisuColors(');
    for (final key in keys) {
      out.writeln('    ${_camel(key)}: ${_color(map[key] as String)},');
    }
    out.writeln('  );');
  }
  out
    ..writeln()
    ..writeln('  static AdvisuColors lerp(AdvisuColors a, AdvisuColors b, double t) => AdvisuColors(');
  for (final key in keys) {
    final field = _camel(key);
    out.writeln('    $field: Color.lerp(a.$field, b.$field, t)!,');
  }
  out
    ..writeln('  );')
    ..writeln('}')
    ..writeln();
}

void _flatColors(StringBuffer out, String name, String doc, Map<String, dynamic> values) {
  out
    ..writeln('/// $doc')
    ..writeln('abstract final class $name {');
  values.forEach((key, hex) {
    out.writeln('  static const Color ${_camel(key)} = ${_color(hex as String)};');
  });
  out
    ..writeln('}')
    ..writeln();
}

void _categorical(StringBuffer out, Map<String, dynamic> categorical) {
  final values = (categorical['values'] as List).cast<String>();
  out
    ..writeln('/// ${categorical[r'$description']}')
    ..writeln('abstract final class AdvisuCategorical {')
    ..writeln('  static const Color onFill = ${_color(categorical['on-fill'] as String)};')
    ..writeln('  static const Color conflict = ${_color(categorical['conflict'] as String)};')
    ..writeln('  static const List<Color> values = [');
  for (final hex in values) {
    out.writeln('    ${_color(hex)},');
  }
  out
    ..writeln('  ];')
    ..writeln('}')
    ..writeln();
}

void _type(StringBuffer out, Map<String, dynamic> font, Map<String, dynamic> type) {
  final family = font['family'] as Map<String, dynamic>;
  final fallback = font['fallback'] as Map<String, dynamic>;
  out
    ..writeln('/// Type scale. Sizes and line heights in logical px; tracking converted from em.')
    ..writeln('/// Families are named for platforms that have them installed; otherwise the platform')
    ..writeln('/// font is used at the same size, weight and tracking (no runtime font download).')
    ..writeln('/// Styles marked `case: upper` in the tokens are upper-cased by the widget that uses them.')
    ..writeln('abstract final class AdvisuType {');
  family.forEach((role, name) {
    out.writeln("  static const String ${role}Family = '$name';");
    final list = (fallback[role] as List).map((f) => "'$f'").join(', ');
    out.writeln('  static const List<String> ${role}Fallback = [$list];');
  });
  type.forEach((key, raw) {
    final spec = raw as Map<String, dynamic>;
    final size = spec['size'] as num;
    final height = (spec['lineHeight'] as num) / size;
    final tracking = (spec['tracking'] as num) * size;
    final role = spec['family'] as String;
    final buffer = StringBuffer()
      ..write('  static const TextStyle ${_camel(key)} = TextStyle(')
      ..write('fontFamily: ${role}Family, fontFamilyFallback: ${role}Fallback, ')
      ..write('fontSize: ${_num(size)}, ')
      ..write('height: ${_round(height)}, ')
      ..write('letterSpacing: ${_round(tracking)}, ')
      ..write('fontWeight: FontWeight.w${spec['weight']}');
    if (spec['numeric'] == 'tabular') {
      buffer.write(', fontFeatures: [FontFeature.tabularFigures()]');
    }
    buffer.write(');');
    out.writeln(buffer);
  });
  out
    ..writeln('}')
    ..writeln();
}

String _round(num value) {
  final rounded = (value * 10000).round() / 10000;
  return _num(rounded);
}

void _shadows(StringBuffer out, Map<String, dynamic> shadow) {
  final light = shadow['light'] as Map<String, dynamic>;
  final dark = shadow['dark'] as Map<String, dynamic>;
  final levels = light.keys.toList();
  out
    ..writeln('/// Elevation shadows per theme.')
    ..writeln('@immutable')
    ..writeln('class AdvisuShadows {')
    ..writeln('  const AdvisuShadows({');
  for (final level in levels) {
    out.writeln('    required this.$level,');
  }
  out.writeln('  });');
  for (final level in levels) {
    out.writeln('  final List<BoxShadow> $level;');
  }
  for (final (name, map) in [('light', light), ('dark', dark)]) {
    out
      ..writeln()
      ..writeln('  static const $name = AdvisuShadows(');
    for (final level in levels) {
      out.writeln('    $level: [');
      for (final raw in (map[level] as List)) {
        final s = raw as Map<String, dynamic>;
        out.writeln(
          '      BoxShadow(color: ${_color(s['color'] as String)}, '
          'offset: Offset(${_num(s['x'] as num)}, ${_num(s['y'] as num)}), '
          'blurRadius: ${_num(s['blur'] as num)}, spreadRadius: ${_num(s['spread'] as num)}),',
        );
      }
      out.writeln('    ],');
    }
    out.writeln('  );');
  }
  out
    ..writeln('}')
    ..writeln();
}

void _motion(StringBuffer out, Map<String, dynamic> motion) {
  out
    ..writeln('/// Motion tokens. ${motion['reducedMotion']}')
    ..writeln('abstract final class AdvisuMotion {');
  (motion['duration'] as Map<String, dynamic>).forEach((key, ms) {
    out.writeln('  static const Duration $key = Duration(milliseconds: $ms);');
  });
  (motion['easing'] as Map<String, dynamic>).forEach((key, points) {
    final p = (points as List).cast<num>().map(_num).join(', ');
    out.writeln('  static const Cubic $key = Cubic($p);');
  });
  out
    ..writeln('}')
    ..writeln();
}

void _layout(StringBuffer out, Map<String, dynamic> layout) {
  out
    ..writeln('/// Layout metrics: breakpoints, containers, grid and chrome sizes.')
    ..writeln('abstract final class AdvisuLayout {');
  for (final group in ['breakpoint', 'container']) {
    (layout[group] as Map<String, dynamic>).forEach((key, value) {
      final name = '$group${_pascal(RegExp(r'^\d').hasMatch(key) ? 'x$key' : key)}';
      out.writeln('  static const double $name = ${_num(value as num)};');
    });
  }
  (layout['grid'] as Map<String, dynamic>).forEach((device, raw) {
    (raw as Map<String, dynamic>).forEach((key, value) {
      out.writeln('  static const double $device${_pascal(key)} = ${_num(value as num)};');
    });
  });
  for (final key in ['rail', 'titleBar', 'tabBar', 'touchTarget']) {
    out.writeln('  static const double $key = ${_num(layout[key] as num)};');
  }
  out
    ..writeln('}')
    ..writeln();
}
