import 'package:flutter/material.dart';

import '../api.dart';
import '../state.dart';
import '../theme.dart';
import '../widgets/logo.dart';

class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key});

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _username = TextEditingController();
  final _password = TextEditingController();
  bool _busy = false;
  bool _obscure = true;
  String? _error;

  @override
  void dispose() {
    _username.dispose();
    _password.dispose();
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
      await app.signIn(_username.text.trim(), _password.text);
    } on ApiException catch (error) {
      if (mounted) {
        setState(
          () => _error = app.t(
            error.status == 401 || error.status == 403 ? 'invalid' : 'error',
          ),
        );
      }
    } catch (_) {
      if (mounted) setState(() => _error = app.t('offline'));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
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
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('×'),
          ),
          TextButton(
            onPressed: () => Navigator.pop(context, controller.text),
            child: const Text('OK'),
          ),
        ],
      ),
    );
    if (next != null && next.trim().isNotEmpty) await app.setApiUrl(next);
  }

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    final theme = Theme.of(context);
    final lines = app.t('tagline').split('\n');
    return Scaffold(
      body: DecoratedBox(
        decoration: BoxDecoration(
          gradient: RadialGradient(
            center: const Alignment(-0.9, -1.1),
            radius: 1.2,
            colors: [
              theme.colorScheme.primary.withValues(alpha: 0.18),
              theme.scaffoldBackgroundColor,
            ],
          ),
        ),
        child: SafeArea(
          child: Align(
            alignment: Alignment.topCenter,
            child: SingleChildScrollView(
              padding: const EdgeInsets.fromLTRB(24, 12, 24, 24),
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 440),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        const Logo(),
                        const Spacer(),
                        TextButton(
                          onPressed: () =>
                              app.setLocale(app.locale == 'tr' ? 'en' : 'tr'),
                          child: Text(
                            app.locale == 'tr' ? 'EN' : 'TR',
                            style: const TextStyle(fontWeight: FontWeight.w700),
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 40),
                    Text(
                      lines.first,
                      style: theme.textTheme.headlineMedium?.copyWith(
                        fontSize: 34,
                      ),
                    ),
                    ShaderMask(
                      shaderCallback: (rect) =>
                          Brand.gradient.createShader(rect),
                      blendMode: BlendMode.srcIn,
                      child: Text(
                        lines.last,
                        style: theme.textTheme.headlineMedium?.copyWith(
                          fontSize: 34,
                          color: Colors.white,
                        ),
                      ),
                    ),
                    const SizedBox(height: 12),
                    Text(
                      app.t('lede'),
                      style: theme.textTheme.bodyLarge?.copyWith(
                        color: theme.colorScheme.onSurfaceVariant,
                        height: 1.45,
                      ),
                    ),
                    const SizedBox(height: 32),
                    Eyebrow(app.t('username')),
                    const SizedBox(height: 8),
                    TextField(
                      key: const Key('username'),
                      controller: _username,
                      autocorrect: false,
                      textInputAction: TextInputAction.next,
                      autofillHints: const [AutofillHints.username],
                      decoration: const InputDecoration(hintText: 'student'),
                    ),
                    const SizedBox(height: 16),
                    Eyebrow(app.t('password')),
                    const SizedBox(height: 8),
                    TextField(
                      key: const Key('password'),
                      controller: _password,
                      obscureText: _obscure,
                      onSubmitted: (_) => _submit(),
                      autofillHints: const [AutofillHints.password],
                      decoration: InputDecoration(
                        suffixIcon: IconButton(
                          icon: Icon(
                            _obscure
                                ? Icons.visibility_outlined
                                : Icons.visibility_off_outlined,
                          ),
                          onPressed: () => setState(() => _obscure = !_obscure),
                        ),
                      ),
                    ),
                    if (_error != null) ...[
                      const SizedBox(height: 12),
                      Text(
                        _error!,
                        key: const Key('login-error'),
                        style: TextStyle(
                          color: theme.colorScheme.error,
                          fontWeight: FontWeight.w500,
                        ),
                      ),
                    ],
                    const SizedBox(height: 20),
                    FilledButton(
                      key: const Key('sign-in'),
                      onPressed: _busy ? null : _submit,
                      child: Text(app.t(_busy ? 'signingIn' : 'signIn')),
                    ),
                    const SizedBox(height: 20),
                    Center(
                      child: Text(
                        app.t('demo'),
                        style: theme.textTheme.bodySmall?.copyWith(
                          color: theme.colorScheme.onSurfaceVariant,
                        ),
                      ),
                    ),
                    Center(
                      child: TextButton(
                        onPressed: _editServer,
                        child: Text(
                          '${app.t('server')}: ${app.apiUrl}',
                          style: theme.textTheme.bodySmall,
                          overflow: TextOverflow.ellipsis,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
