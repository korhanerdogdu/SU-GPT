import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';

import '../api.dart';
import '../design/icons.dart';
import '../design/motion.dart';
import '../design/theme.dart';
import '../design/tokens.dart';
import '../state.dart';
import '../widgets/logo.dart';
import '../widgets/ui.dart';

const heroAsset = 'assets/brand/hero-path-crop.webp';
const heroAspect = 1130 / 900;

/// Branded sign-in and sign-up in one step: e-mail, password, "Continue". The server signs a
/// returning student in or creates the account (`POST /auth/continue`); nothing else is asked.
/// Phone: one column (brand, promise, illustration, form). Tablet and wider: the brand panel and
/// the form sit side by side, as on the web's split layout.
class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key});

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _username = TextEditingController();
  final _password = TextEditingController();
  final _passwordFocus = FocusNode();
  bool _busy = false;
  bool _obscure = true;
  bool _prefilled = false;
  String? _error;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_prefilled) return;
    _prefilled = true;
    _username.text = AppScope.of(context).lastIdentifier;
  }

  @override
  void dispose() {
    _username.dispose();
    _password.dispose();
    _passwordFocus.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    final app = AppScope.of(context);
    if (_username.text.trim().isEmpty || _password.text.isEmpty) {
      setState(() => _error = app.t('missing'));
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final created = await app.continueWithEmail(_username.text.trim(), _password.text);
      if (created && mounted) {
        ScaffoldMessenger.maybeOf(context)?.showSnackBar(SnackBar(content: Text(app.t('created'))));
      }
    } on ApiException catch (error) {
      if (mounted) {
        // The server's own message is already localised and says exactly what to change.
        final message = error.code != null
            ? error.message
            : app.t(error.status == 401 || error.status == 403 ? 'invalid' : 'error');
        setState(() => _error = message);
      }
    } catch (_) {
      if (mounted) setState(() => _error = app.t('offline'));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  /// The address that last signed in here: offer the saved password; otherwise a new one.
  bool get _returning {
    final last = AppScope.of(context).lastIdentifier;
    return last.isNotEmpty && _username.text.trim().toLowerCase() == last;
  }

  void _fillDemo() {
    _username.text = 'student';
    _password.text = 'student';
    setState(() => _error = null);
  }

  Future<void> _editServer() async {
    final app = AppScope.of(context);
    final controller = TextEditingController(text: app.apiUrl);
    final next = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(app.t('server')),
        content: TextField(
          controller: controller,
          keyboardType: TextInputType.url,
          autocorrect: false,
          autofocus: true,
          decoration: const InputDecoration(prefixIcon: AdvisuIcon(AdvisuIcons.server, size: 20)),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: Text(app.t('cancel'))),
          FilledButton(
            style: FilledButton.styleFrom(minimumSize: const Size(88, minTapTarget)),
            onPressed: () => Navigator.pop(context, controller.text),
            child: Text(app.t('ok')),
          ),
        ],
      ),
    );
    controller.dispose();
    if (next != null && next.trim().isNotEmpty) await app.setApiUrl(next);
  }

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    final wide = MediaQuery.sizeOf(context).width >= AdvisuLayout.breakpointMd;
    final margin = pageMargin(context);
    final header = Row(
      children: [
        Logo(markSize: 40, fontSize: 24, intro: true, thinking: _busy, interactive: true, semanticLabel: app.t('logoLabel')),
        const Spacer(),
        _LocaleToggle(app: app),
      ],
    );

    final body = wide
        ? Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    _Promise(app: app),
                    const SizedBox(height: AdvisuSpace.s3),
                    Text(app.t('lede'), style: AdvisuType.body.copyWith(color: context.colors.foregroundMuted)),
                    const SizedBox(height: AdvisuSpace.s8),
                    const Center(child: PrintFrame(asset: heroAsset, aspectRatio: heroAspect, maxHeight: 320)),
                  ],
                ),
              ),
              const SizedBox(width: AdvisuSpace.s10),
              SizedBox(width: 400, child: _form(app)),
            ],
          )
        // Phone: the illustration and the promise set the tone, the form stays above the fold
        // on a 390×844 screen, and the explanatory lede follows the form.
        : Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              // Kept compact so "Continue" stays above the fold with the new-password hint.
              const Center(child: PrintFrame(asset: heroAsset, aspectRatio: heroAspect, maxHeight: 92, padding: AdvisuSpace.s2)),
              const SizedBox(height: AdvisuSpace.s4),
              _Promise(app: app),
              const SizedBox(height: AdvisuSpace.s4),
              _form(app),
              const SizedBox(height: AdvisuSpace.s6),
              Text(app.t('lede'), style: AdvisuType.body.copyWith(color: context.colors.foregroundMuted)),
            ],
          );

    return Scaffold(
      body: Stack(
        children: [
          const Positioned.fill(child: _BrandWash()),
          SafeArea(
            child: SingleChildScrollView(
              padding: EdgeInsets.fromLTRB(margin, AdvisuSpace.s2, margin, AdvisuSpace.s8),
              child: Center(
                child: ConstrainedBox(
                  constraints: BoxConstraints(maxWidth: wide ? AdvisuLayout.containerPage : AdvisuLayout.containerProse),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      header,
                      SizedBox(height: wide ? AdvisuSpace.s12 : AdvisuSpace.s4),
                      body,
                      const SizedBox(height: AdvisuSpace.s8),
                      Text(
                        app.t('footer'),
                        textAlign: TextAlign.center,
                        style: AdvisuType.caption.copyWith(color: context.colors.foregroundMuted),
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _form(AppState app) {
    final colors = context.colors;
    final motion = Motion.of(context);
    return SurfaceCard(
      elevated: true,
      padding: const EdgeInsets.all(AdvisuSpace.s5),
      child: AutofillGroup(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Semantics(
              header: true,
              child: Text(app.t('welcome'), style: AdvisuType.titleLg.copyWith(color: colors.foreground)),
            ),
            const SizedBox(height: AdvisuSpace.s1),
            Text(app.t('welcomeSub'), style: AdvisuType.bodySm.copyWith(color: colors.foregroundMuted)),
            const SizedBox(height: AdvisuSpace.s5),
            _FieldLabel(app.t('email')),
            TextField(
              key: const Key('username'),
              controller: _username,
              autocorrect: false,
              enableSuggestions: false,
              keyboardType: TextInputType.emailAddress,
              textInputAction: TextInputAction.next,
              autofillHints: const [AutofillHints.email, AutofillHints.username],
              onSubmitted: (_) => _passwordFocus.requestFocus(),
              onChanged: (_) => setState(() {}),
              decoration: InputDecoration(
                hintText: app.t('emailHint'),
                prefixIcon: const AdvisuIcon(AdvisuIcons.user, size: 20),
              ),
            ),
            const SizedBox(height: AdvisuSpace.s4),
            _FieldLabel(app.t('password')),
            TextField(
              key: const Key('password'),
              controller: _password,
              focusNode: _passwordFocus,
              obscureText: _obscure,
              textInputAction: TextInputAction.go,
              onSubmitted: (_) => _submit(),
              autofillHints: [_returning ? AutofillHints.password : AutofillHints.newPassword],
              decoration: InputDecoration(
                helperText: _returning ? null : app.t('passwordNewHint'),
                prefixIcon: const AdvisuIcon(AdvisuIcons.key, size: 20),
                suffixIcon: IconButton(
                  tooltip: app.t(_obscure ? 'showPassword' : 'hidePassword'),
                  icon: AdvisuIcon(_obscure ? AdvisuIcons.eye : AdvisuIcons.eyeOff, size: 20),
                  onPressed: () => setState(() => _obscure = !_obscure),
                ),
              ),
            ),
            AnimatedSize(
              duration: motion.base,
              curve: AdvisuMotion.standard,
              alignment: Alignment.topCenter,
              child: _error == null
                  ? const SizedBox(width: double.infinity)
                  : Padding(
                      padding: const EdgeInsets.only(top: AdvisuSpace.s4),
                      child: InlineNotice(_error!, textKey: const Key('login-error')),
                    ),
            ),
            const SizedBox(height: AdvisuSpace.s6),
            DecoratedBox(
              decoration: BoxDecoration(
                borderRadius: BorderRadius.circular(AdvisuRadius.control),
                boxShadow: _busy ? null : context.advisu.shadows.primary,
              ),
              child: FilledButton(
                key: const Key('sign-in'),
                onPressed: _busy ? null : _submit,
                child: Row(
                  mainAxisAlignment: MainAxisAlignment.center,
                  children: [
                    if (_busy) ...[const ButtonSpinner(), const SizedBox(width: AdvisuSpace.s3)],
                    Flexible(child: Text(app.t(_busy ? 'continuing' : 'continue'), overflow: TextOverflow.ellipsis)),
                    if (!_busy) ...[const SizedBox(width: AdvisuSpace.s2), const AdvisuIcon(AdvisuIcons.arrowRight, size: 20)],
                  ],
                ),
              ),
            ),
            const SizedBox(height: AdvisuSpace.s3),
            Text(
              app.t('consent'),
              textAlign: TextAlign.center,
              style: AdvisuType.caption.copyWith(color: colors.foregroundMuted),
            ),
            const SizedBox(height: AdvisuSpace.s5),
            Row(
              children: [
                const Expanded(child: Divider()),
                ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 240),
                  child: Padding(
                    padding: const EdgeInsets.symmetric(horizontal: AdvisuSpace.s3),
                    child: Eyebrow(app.t('demo'), textAlign: TextAlign.center),
                  ),
                ),
                const Expanded(child: Divider()),
              ],
            ),
            const SizedBox(height: AdvisuSpace.s2),
            Wrap(
              alignment: WrapAlignment.center,
              spacing: AdvisuSpace.s2,
              children: [
                // Demo shortcut in debug builds only; release builds show just the form.
                if (kDebugMode)
                  TextButton.icon(
                    key: const Key('demo-fill'),
                    onPressed: _busy ? null : _fillDemo,
                    icon: const AdvisuIcon(AdvisuIcons.user, size: 18),
                    label: Text(app.t('demoFill')),
                  ),
                TextButton.icon(
                  onPressed: _editServer,
                  icon: const AdvisuIcon(AdvisuIcons.server, size: 18),
                  label: Text(app.t('server')),
                ),
              ],
            ),
            Text(
              app.apiUrl,
              textAlign: TextAlign.center,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: AdvisuType.data.copyWith(color: colors.foregroundMuted),
            ),
          ],
        ),
      ),
    );
  }
}

class _FieldLabel extends StatelessWidget {
  const _FieldLabel(this.text);
  final String text;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(bottom: AdvisuSpace.s2),
    child: Text(text, style: AdvisuType.label.copyWith(color: context.colors.foreground, fontWeight: FontWeight.w600)),
  );
}

/// Eyebrow and the two-line promise, the second line in primary-emphasis.
class _Promise extends StatelessWidget {
  const _Promise({required this.app});
  final AppState app;

  @override
  Widget build(BuildContext context) {
    final colors = context.colors;
    final lines = app.t('tagline').split('\n');
    final wide = MediaQuery.sizeOf(context).width >= AdvisuLayout.breakpointMd;
    final headline = wide ? AdvisuType.displayMd : AdvisuType.headline;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Eyebrow(app.t('eyebrow'), color: colors.primaryEmphasis, marker: true),
        const SizedBox(height: AdvisuSpace.s2),
        Semantics(
          header: true,
          child: Text.rich(
            TextSpan(
              children: [
                TextSpan(text: '${lines.first}\n', style: headline.copyWith(color: colors.foreground, fontWeight: FontWeight.w800)),
                TextSpan(text: lines.last, style: headline.copyWith(color: colors.primaryEmphasis, fontWeight: FontWeight.w800)),
              ],
            ),
          ),
        ),
      ],
    );
  }
}

class _LocaleToggle extends StatelessWidget {
  const _LocaleToggle({required this.app});
  final AppState app;

  @override
  Widget build(BuildContext context) {
    final next = app.locale == 'tr' ? 'en' : 'tr';
    return Tooltip(
      message: app.t('switchLanguage'),
      child: OutlinedButton.icon(
        key: const Key('locale-toggle'),
        style: OutlinedButton.styleFrom(
          padding: const EdgeInsets.symmetric(horizontal: AdvisuSpace.s3),
          backgroundColor: context.colors.surface,
        ),
        onPressed: () => app.setLocale(next),
        icon: const AdvisuIcon(AdvisuIcons.globe, size: 18),
        label: Text(next.toUpperCase(), semanticsLabel: next == 'en' ? 'English' : 'Türkçe'),
      ),
    );
  }
}

/// A soft wash of primary-subtle in the top-left corner and a faint dot grid, as on the web.
class _BrandWash extends StatelessWidget {
  const _BrandWash();

  @override
  Widget build(BuildContext context) {
    final colors = context.colors;
    return IgnorePointer(
      child: CustomPaint(
        painter: _DotGridPainter(colors.border),
        child: DecoratedBox(
          decoration: BoxDecoration(
            gradient: RadialGradient(
              center: const Alignment(-1, -1),
              radius: 1.1,
              colors: [colors.primarySubtle, colors.background.withValues(alpha: 0)],
            ),
          ),
        ),
      ),
    );
  }
}

class _DotGridPainter extends CustomPainter {
  _DotGridPainter(this.color);
  final Color color;

  @override
  void paint(Canvas canvas, Size size) {
    final paint = Paint()..color = color;
    const step = AdvisuSpace.s6;
    final limit = size.height * 0.45;
    for (var y = step; y < limit; y += step) {
      final fade = 1 - y / limit;
      paint.color = color.withValues(alpha: color.a * fade);
      for (var x = step; x < size.width; x += step) {
        canvas.drawCircle(Offset(x, y), 1, paint);
      }
    }
  }

  @override
  bool shouldRepaint(_DotGridPainter old) => old.color != color;
}
