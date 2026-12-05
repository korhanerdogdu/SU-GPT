import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';

import '../api.dart';
import '../design/icons.dart';
import '../design/motion.dart';
import '../design/theme.dart';
import '../design/tokens.dart';
import '../state.dart';
import '../widgets/answer_view.dart';
import '../widgets/logo.dart';
import '../widgets/onboarding.dart';
import '../widgets/ui.dart';
import '../widgets/usage_meter.dart';

const spotChatAsset = 'assets/brand/spot-chat.webp';

class _Turn {
  _Turn({required this.fromUser, required this.text, this.pending = false});
  final bool fromUser;
  String text;
  Answer? answer;
  bool pending;
}

class ChatScreen extends StatefulWidget {
  const ChatScreen({super.key});

  @override
  State<ChatScreen> createState() => _ChatScreenState();
}

class _ChatScreenState extends State<ChatScreen> with SingleTickerProviderStateMixin {
  final _input = TextEditingController();
  final _scroll = ScrollController();
  final List<_Turn> _turns = [];
  String _sessionId = newSessionId();
  bool _busy = false;
  Usage? _usage;
  bool _loaded = false;

  /// True while a student without a saved program or entry term sees the guided onboarding in
  /// place of the empty state. Sending any question (typed or a starter) ends it.
  bool _onboarding = false;

  /// 0…1 "lift" of the app-bar mark: rises with scroll speed, springs back when scrolling stops.
  late final AnimationController _lift = AnimationController(vsync: this);

  @override
  void initState() {
    super.initState();
    _input.addListener(_onInputChanged);
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_loaded) {
      _loaded = true;
      _refreshUsage();
      _checkProfile();
    }
  }

  @override
  void dispose() {
    _input
      ..removeListener(_onInputChanged)
      ..dispose();
    _scroll.dispose();
    _lift.dispose();
    super.dispose();
  }

  void _onInputChanged() => setState(() {});

  bool _onScroll(ScrollNotification notification) {
    if (!Motion.of(context).ambient || notification.depth != 0) return false;
    if (notification is ScrollUpdateNotification && notification.scrollDelta != null) {
      final target = math.min(1.0, notification.scrollDelta!.abs() / 14);
      if (target > _lift.value) _lift.value = target;
    } else if (notification is ScrollEndNotification ||
        (notification is UserScrollNotification && notification.direction == ScrollDirection.idle)) {
      _lift.animateTo(0, duration: AdvisuMotion.slow, curve: AdvisuMotion.spring);
    }
    return false;
  }

  Future<void> _refreshUsage() async {
    final app = AppScope.of(context);
    final session = app.session;
    if (session == null) return;
    try {
      final usage = await app.api.usage(session.username);
      if (mounted) setState(() => _usage = usage);
    } catch (error) {
      app.handleAuthFailure(error);
    }
  }

  /// A saved program and curriculum term make answers personal; ask for them when absent. A
  /// failed check never blocks the chat (it just shows the regular empty state).
  Future<void> _checkProfile() async {
    final app = AppScope.of(context);
    final session = app.session;
    if (session == null) return;
    try {
      final profile = await app.api.profile(session.username);
      if (mounted && _turns.isEmpty) setState(() => _onboarding = !profile.isComplete);
    } catch (error) {
      app.handleAuthFailure(error);
    }
  }

  Future<void> _send(String raw) async {
    final app = AppScope.of(context);
    final question = raw.trim();
    final session = app.session;
    if (question.isEmpty || _busy || session == null) return;
    final reply = _Turn(fromUser: false, text: '', pending: true);
    setState(() {
      _turns
        ..add(_Turn(fromUser: true, text: question))
        ..add(reply);
      _busy = true;
      _onboarding = false;
      _input.clear();
    });
    _scrollToEnd();
    try {
      final answer = await app.api.askStream(
        username: session.username,
        question: question,
        sessionId: _sessionId,
        onToken: (delta) {
          if (!mounted) return;
          final follow = _nearBottom;
          setState(() => reply.text += delta);
          if (follow) _scrollToEnd(jump: true);
        },
      );
      reply
        ..text = answer.text
        ..answer = answer;
    } on ApiException catch (error) {
      if (app.handleAuthFailure(error)) return;
      reply.text = app.t(error.status == 429 ? 'limitReached' : 'error');
    } catch (_) {
      reply.text = app.t('offline');
    } finally {
      reply.pending = false;
      if (mounted) {
        setState(() => _busy = false);
        _scrollToEnd();
        _refreshUsage();
      }
    }
  }

  bool get _nearBottom =>
      !_scroll.hasClients || _scroll.position.maxScrollExtent - _scroll.offset < AdvisuSpace.s20;

  void _scrollToEnd({bool jump = false}) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || !_scroll.hasClients) return;
      final end = _scroll.position.maxScrollExtent;
      final duration = Motion.of(context).moderate;
      if (jump || duration == Duration.zero) {
        _scroll.jumpTo(end);
      } else {
        _scroll.animateTo(end, duration: duration, curve: AdvisuMotion.decelerate);
      }
    });
  }

  void _newChat() => setState(() {
    _turns.clear();
    _sessionId = newSessionId();
  });

  Future<void> _openHistory() async {
    final app = AppScope.of(context);
    final session = app.session;
    if (session == null) return;
    final picked = await showModalBottomSheet<ConversationSummary>(
      context: context,
      isScrollControlled: true,
      builder: (context) => _HistorySheet(app: app, future: app.api.conversations(session.username)),
    );
    if (picked == null || !mounted) return;
    try {
      final messages = await app.api.conversation(picked.sessionId);
      setState(() {
        _sessionId = picked.sessionId;
        _turns
          ..clear()
          ..addAll([for (final message in messages) _Turn(fromUser: message.fromUser, text: message.text)]);
      });
      _scrollToEnd();
    } catch (error) {
      app.handleAuthFailure(error);
    }
  }

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    return Scaffold(
      appBar: AppBar(
        title: FittedBox(
          fit: BoxFit.scaleDown,
          alignment: Alignment.centerLeft,
          child: Logo(
            markSize: 32,
            fontSize: 20,
            interactive: true,
            thinking: _busy,
            scrollProgress: _lift,
            semanticLabel: app.t('logoLabel'),
          ),
        ),
        actions: [
          UsageMeter(usage: _usage),
          IconButton(
            key: const Key('history'),
            tooltip: app.t('history'),
            onPressed: _openHistory,
            icon: const AdvisuIcon(AdvisuIcons.history),
          ),
          IconButton(
            key: const Key('new-chat'),
            tooltip: app.t('newChat'),
            onPressed: _busy ? null : _newChat,
            icon: const AdvisuIcon(AdvisuIcons.newChat),
          ),
          const SizedBox(width: AdvisuSpace.s1),
        ],
        bottom: PreferredSize(
          preferredSize: const Size.fromHeight(1),
          child: Divider(color: context.colors.border),
        ),
      ),
      body: Column(
        children: [
          Expanded(
            child: NotificationListener<ScrollNotification>(
              onNotification: _onScroll,
              child: AnimatedSwitcher(
                duration: Motion.of(context).fade(AdvisuMotion.base),
                switchInCurve: AdvisuMotion.decelerate,
                switchOutCurve: AdvisuMotion.accelerate,
                child: _turns.isNotEmpty
                    ? _thread(app)
                    : _onboarding
                    ? ChatOnboarding(
                        key: const Key('chat-onboarding'),
                        onSend: _send,
                        disabled: _busy,
                        onDismiss: () => setState(() => _onboarding = false),
                      )
                    : _empty(app),
              ),
            ),
          ),
          _composer(app),
        ],
      ),
    );
  }

  Widget _empty(AppState app) {
    final colors = context.colors;
    final name = app.session?.username ?? '';
    final display = name.isEmpty ? '' : '${name[0].toUpperCase()}${name.substring(1)}';
    const icons = [AdvisuIcons.audit, AdvisuIcons.listCheck, AdvisuIcons.calendar, AdvisuIcons.trend];
    return PageBody(
      key: const Key('chat-empty'),
      children: [
        const SizedBox(height: AdvisuSpace.s4),
        const Center(child: PrintFrame(asset: spotChatAsset, aspectRatio: 1, maxHeight: 136, padding: AdvisuSpace.s1, zoom: 1.45)),
        const SizedBox(height: AdvisuSpace.s6),
        Semantics(
          header: true,
          child: Text(
            app.t('hello', {'name': display}),
            textAlign: TextAlign.center,
            style: AdvisuType.headline.copyWith(color: colors.foreground),
          ),
        ),
        const SizedBox(height: AdvisuSpace.s2),
        Text(
          app.t('helloSub'),
          textAlign: TextAlign.center,
          style: AdvisuType.body.copyWith(color: colors.foregroundMuted),
        ),
        const SizedBox(height: AdvisuSpace.s8),
        Eyebrow(app.t('startersHeading')),
        const SizedBox(height: AdvisuSpace.s3),
        for (var i = 0; i < 4; i++)
          Padding(
            padding: const EdgeInsets.only(bottom: AdvisuSpace.s2),
            child: _StarterCard(
              key: Key('starter-$i'),
              icon: icons[i],
              label: app.t('starter${i + 1}'),
              onTap: _busy ? null : () => _send(app.t('starter${i + 1}')),
            ),
          ),
        const SizedBox(height: AdvisuSpace.s4),
        Row(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            AdvisuIcon(AdvisuIcons.globe, size: AdvisuIconMetrics.sizeSm, color: colors.foregroundMuted),
            const SizedBox(width: AdvisuSpace.s2),
            Flexible(
              child: Text(app.t('answerLanguage'), style: AdvisuType.caption.copyWith(color: colors.foregroundMuted)),
            ),
          ],
        ),
      ],
    );
  }

  Widget _thread(AppState app) {
    final margin = pageMargin(context);
    return ListView.builder(
      key: const Key('chat-thread'),
      controller: _scroll,
      padding: EdgeInsets.fromLTRB(margin, AdvisuSpace.s4, margin, AdvisuSpace.s4),
      itemCount: _turns.length,
      itemBuilder: (context, index) {
        final turn = _turns[index];
        return Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: AdvisuLayout.containerProse),
            child: turn.fromUser ? _UserBubble(text: turn.text) : _AssistantCard(turn: turn),
          ),
        );
      },
    );
  }

  Widget _composer(AppState app) {
    final c = context.colors;
    final canSend = !_busy && _input.text.trim().isNotEmpty;
    final margin = pageMargin(context);
    return DecoratedBox(
      decoration: BoxDecoration(
        color: c.background,
        border: Border(top: BorderSide(color: c.border)),
      ),
      child: SafeArea(
        top: false,
        child: Padding(
          padding: EdgeInsets.fromLTRB(margin, AdvisuSpace.s3, margin, AdvisuSpace.s3),
          child: Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: AdvisuLayout.containerProse),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Row(
                    crossAxisAlignment: CrossAxisAlignment.end,
                    children: [
                      Expanded(
                        child: TextField(
                          key: const Key('composer'),
                          controller: _input,
                          minLines: 1,
                          maxLines: 5,
                          textInputAction: TextInputAction.send,
                          textCapitalization: TextCapitalization.sentences,
                          onSubmitted: _send,
                          decoration: InputDecoration(hintText: app.t('ask'), fillColor: c.surface),
                        ),
                      ),
                      const SizedBox(width: AdvisuSpace.s2),
                      AnimatedScale(
                        scale: canSend ? 1 : 0.92,
                        duration: Motion.of(context).base,
                        curve: AdvisuMotion.spring,
                        child: IconButton.filled(
                          key: const Key('send'),
                          tooltip: app.t('send'),
                          style: IconButton.styleFrom(
                            backgroundColor: c.primary,
                            foregroundColor: c.onPrimary,
                            disabledBackgroundColor: c.surfaceSunken,
                            disabledForegroundColor: c.foregroundMuted,
                            minimumSize: const Size.square(52),
                            shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(AdvisuRadius.control)),
                          ),
                          onPressed: canSend ? () => _send(_input.text) : null,
                          icon: _busy ? const ButtonSpinner() : const AdvisuIcon(AdvisuIcons.arrowUp),
                        ),
                      ),
                    ],
                  ),
                  // Calm, always visible: answers can be wrong.
                  Padding(
                    padding: const EdgeInsets.only(top: AdvisuSpace.s2),
                    child: Text(
                      app.t('disclaimer'),
                      key: const Key('disclaimer'),
                      textAlign: TextAlign.center,
                      style: AdvisuType.caption.copyWith(color: c.foregroundMuted),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _StarterCard extends StatelessWidget {
  const _StarterCard({super.key, required this.icon, required this.label, required this.onTap});
  final AdvisuIconData icon;
  final String label;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Material(
      color: c.surface,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(AdvisuRadius.card - 4),
        side: BorderSide(color: c.border),
      ),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: onTap,
        child: ConstrainedBox(
          constraints: const BoxConstraints(minHeight: 64),
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: AdvisuSpace.s3, vertical: AdvisuSpace.s3),
            child: Row(
              children: [
                IconTile(icon),
                const SizedBox(width: AdvisuSpace.s3),
                Expanded(
                  child: Text(label, style: AdvisuType.body.copyWith(color: c.foreground, fontWeight: FontWeight.w600)),
                ),
                const SizedBox(width: AdvisuSpace.s2),
                AdvisuIcon(AdvisuIcons.arrowUpRight, size: AdvisuIconMetrics.sizeMd, color: c.foregroundMuted),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _UserBubble extends StatelessWidget {
  const _UserBubble({required this.text});
  final String text;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Align(
      alignment: AlignmentDirectional.centerEnd,
      child: FractionallySizedBox(
        widthFactor: 0.86,
        alignment: AlignmentDirectional.centerEnd,
        child: Align(
          alignment: AlignmentDirectional.centerEnd,
          child: Container(
            margin: const EdgeInsets.only(bottom: AdvisuSpace.s4),
            padding: const EdgeInsets.symmetric(horizontal: AdvisuSpace.s4, vertical: AdvisuSpace.s3),
            decoration: BoxDecoration(
              color: c.primary,
              borderRadius: const BorderRadiusDirectional.only(
                topStart: Radius.circular(AdvisuRadius.card),
                topEnd: Radius.circular(AdvisuRadius.card),
                bottomStart: Radius.circular(AdvisuRadius.card),
                bottomEnd: Radius.circular(AdvisuRadius.xs),
              ),
              boxShadow: context.advisu.shadows.sm,
            ),
            child: SelectableText(text, style: AdvisuType.body.copyWith(color: c.onPrimary)),
          ),
        ),
      ),
    );
  }
}

class _AssistantCard extends StatelessWidget {
  const _AssistantCard({required this.turn});
  final _Turn turn;

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    final c = context.colors;
    final waiting = turn.pending && turn.text.isEmpty;
    final streaming = turn.pending && turn.text.isNotEmpty;
    return Padding(
      padding: const EdgeInsets.only(bottom: AdvisuSpace.s5),
      child: SurfaceCard(
        padding: const EdgeInsets.fromLTRB(AdvisuSpace.s4, AdvisuSpace.s3, AdvisuSpace.s4, AdvisuSpace.s4),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                BrandMark(size: 24, thinking: turn.pending),
                const SizedBox(width: AdvisuSpace.s2),
                Text('adviSU', style: AdvisuType.label.copyWith(color: c.foreground, fontWeight: FontWeight.w700)),
                const SizedBox(width: AdvisuSpace.s2),
                Expanded(
                  child: Align(
                    alignment: AlignmentDirectional.centerEnd,
                    child: (turn.answer?.verified ?? false)
                        ? StatusChip(label: app.t('verified'), tone: Tone.success, icon: AdvisuIcons.shieldCheck)
                        : const SizedBox.shrink(),
                  ),
                ),
              ],
            ),
            const SizedBox(height: AdvisuSpace.s3),
            if (waiting)
              Semantics(
                liveRegion: true,
                child: Text(app.t('thinking'), style: AdvisuType.body.copyWith(color: c.foregroundMuted)),
              )
            else
              Semantics(
                liveRegion: !streaming,
                hint: streaming ? app.t('writing') : null,
                child: AnswerView(text: turn.text, answer: turn.answer, streaming: streaming),
              ),
          ],
        ),
      ),
    );
  }
}

class _HistorySheet extends StatelessWidget {
  const _HistorySheet({required this.app, required this.future});
  final AppState app;
  final Future<List<ConversationSummary>> future;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return SafeArea(
      child: ConstrainedBox(
        constraints: BoxConstraints(maxHeight: MediaQuery.sizeOf(context).height * 0.7),
        child: FutureBuilder<List<ConversationSummary>>(
          future: future,
          builder: (context, snapshot) {
            final items = snapshot.data ?? const <ConversationSummary>[];
            return ListView(
              shrinkWrap: true,
              padding: const EdgeInsets.fromLTRB(AdvisuSpace.s4, 0, AdvisuSpace.s4, AdvisuSpace.s4),
              children: [
                Semantics(
                  header: true,
                  child: Text(app.t('history'), style: AdvisuType.titleLg.copyWith(color: c.foreground)),
                ),
                const SizedBox(height: AdvisuSpace.s3),
                if (snapshot.connectionState != ConnectionState.done)
                  const Padding(
                    padding: EdgeInsets.all(AdvisuSpace.s6),
                    child: Center(child: CircularProgressIndicator()),
                  )
                else if (items.isEmpty)
                  Padding(
                    padding: const EdgeInsets.symmetric(vertical: AdvisuSpace.s4),
                    child: Text(app.t('noHistory'), style: AdvisuType.body.copyWith(color: c.foregroundMuted)),
                  )
                else
                  for (final item in items)
                    ListTile(
                      contentPadding: const EdgeInsets.symmetric(horizontal: AdvisuSpace.s2),
                      leading: const AdvisuIcon(AdvisuIcons.chat, size: AdvisuIconMetrics.sizeMd),
                      title: Text(item.title, maxLines: 2, overflow: TextOverflow.ellipsis),
                      trailing: const AdvisuIcon(AdvisuIcons.arrowRight, size: AdvisuIconMetrics.sizeSm),
                      onTap: () => Navigator.pop(context, item),
                    ),
              ],
            );
          },
        ),
      ),
    );
  }
}
