import 'package:flutter/widgets.dart';

import 'tokens.dart';

/// Token motion resolved against the platform's reduced-motion setting.
///
/// Rule from tokens.json: under reduced motion every duration becomes zero except opacity fades,
/// which drop to `fast`; ambient and scroll-linked motion stop.
@immutable
class Motion {
  const Motion._(this.reduced);

  factory Motion.of(BuildContext context) =>
      Motion._(MediaQuery.maybeDisableAnimationsOf(context) ?? false);

  final bool reduced;

  Duration _move(Duration value) => reduced ? Duration.zero : value;

  Duration get instant => _move(AdvisuMotion.instant);
  Duration get fast => _move(AdvisuMotion.fast);
  Duration get base => _move(AdvisuMotion.base);
  Duration get moderate => _move(AdvisuMotion.moderate);
  Duration get slow => _move(AdvisuMotion.slow);
  Duration get deliberate => _move(AdvisuMotion.deliberate);

  /// Opacity-only transitions keep a short fade so state changes are still perceivable.
  Duration fade(Duration value) => reduced ? AdvisuMotion.fast : value;

  /// Ambient loops (thinking, breathing) and scroll-linked motion are off when reduced.
  bool get ambient => !reduced;
}
