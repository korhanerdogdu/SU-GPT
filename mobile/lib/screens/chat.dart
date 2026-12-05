import 'package:flutter/material.dart';

import '../api.dart';
import '../state.dart';
import '../widgets/answer_view.dart';
import '../widgets/logo.dart';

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

class _ChatScreenState extends State<ChatScreen> {
  final _input = TextEditingController();
  final _scroll = ScrollController();
  final List<_Turn> _turns = [];
  String _sessionId = newSessionId();
  bool _busy = false;
  Usage? _usage;
  bool _loaded = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_loaded) {
      _loaded = true;
      _refreshUsage();
    }
  }

  @override
  void dispose() {
    _input.dispose();
    _scroll.dispose();
    super.dispose();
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
      _input.clear();
    });
    _scrollToEnd();
    try {
      final answer = await app.api.ask(
        username: session.username,
        question: question,
        sessionId: _sessionId,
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

  void _scrollToEnd() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (_scroll.hasClients) {
        _scroll.animateTo(
          _scroll.position.maxScrollExtent,
          duration: const Duration(milliseconds: 250),
          curve: Curves.easeOut,
        );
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
      showDragHandle: true,
      builder: (context) => FutureBuilder<List<ConversationSummary>>(
        future: app.api.conversations(session.username),
        builder: (context, snapshot) {
          final items = snapshot.data ?? const <ConversationSummary>[];
          return SafeArea(
            child: ListView(
              shrinkWrap: true,
              padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
              children: [
                Text(
                  app.t('history'),
                  style: Theme.of(context).textTheme.titleLarge,
                ),
                const SizedBox(height: 8),
                if (snapshot.connectionState != ConnectionState.done)
                  const Padding(
                    padding: EdgeInsets.all(24),
                    child: Center(child: CircularProgressIndicator()),
                  )
                else if (items.isEmpty)
                  Padding(
                    padding: const EdgeInsets.symmetric(vertical: 16),
                    child: Text(app.t('noHistory')),
                  )
                else
                  for (final item in items)
                    ListTile(
                      contentPadding: EdgeInsets.zero,
                      leading: const Icon(Icons.chat_bubble_outline_rounded),
                      title: Text(
                        item.title,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                      ),
                      onTap: () => Navigator.pop(context, item),
                    ),
              ],
            ),
          );
        },
      ),
    );
    if (picked == null || !mounted) return;
    try {
      final messages = await app.api.conversation(picked.sessionId);
      setState(() {
        _sessionId = picked.sessionId;
        _turns
          ..clear()
          ..addAll([
            for (final message in messages)
              _Turn(fromUser: message.fromUser, text: message.text),
          ]);
      });
      _scrollToEnd();
    } catch (error) {
      app.handleAuthFailure(error);
    }
  }

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    final theme = Theme.of(context);
    final usage = _usage;
    return Scaffold(
      appBar: AppBar(
        titleSpacing: 16,
        title: const FittedBox(
          fit: BoxFit.scaleDown,
          alignment: Alignment.centerLeft,
          child: Logo(markSize: 30, fontSize: 21),
        ),
        actions: [
          if (usage != null && !usage.exempt)
            Padding(
              padding: const EdgeInsets.only(right: 4),
              child: Center(
                child: Tooltip(
                  message: app.t('dailyLimit', {
                    'remaining': usage.remaining,
                    'limit': usage.limit,
                  }),
                  child: Container(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 10,
                      vertical: 6,
                    ),
                    decoration: BoxDecoration(
                      borderRadius: BorderRadius.circular(20),
                      border: Border.all(color: theme.colorScheme.outline),
                    ),
                    child: Text(
                      '${usage.remaining}/${usage.limit}',
                      style: theme.textTheme.labelMedium?.copyWith(
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ),
                ),
              ),
            ),
          IconButton(
            tooltip: app.t('history'),
            onPressed: _openHistory,
            icon: const Icon(Icons.history_rounded),
          ),
          IconButton(
            tooltip: app.t('newChat'),
            onPressed: _newChat,
            icon: const Icon(Icons.edit_square),
          ),
          const SizedBox(width: 4),
        ],
      ),
      body: Column(
        children: [
          Expanded(
            child: _turns.isEmpty ? _empty(app, theme) : _thread(app, theme),
          ),
          _composer(app, theme),
        ],
      ),
    );
  }

  Widget _empty(AppState app, ThemeData theme) {
    final name = app.session?.username ?? '';
    final display = name.isEmpty
        ? ''
        : '${name[0].toUpperCase()}${name.substring(1)}';
    const icons = [
      Icons.school_outlined,
      Icons.calendar_month_outlined,
      Icons.checklist_rounded,
      Icons.trending_up_rounded,
    ];
    return ListView(
      padding: const EdgeInsets.fromLTRB(20, 28, 20, 16),
      children: [
        const Center(child: LogoMark(size: 60)),
        const SizedBox(height: 16),
        Text(
          app.t('hello', {'name': display}),
          textAlign: TextAlign.center,
          style: theme.textTheme.headlineMedium,
        ),
        const SizedBox(height: 8),
        Text(
          app.t('helloSub'),
          textAlign: TextAlign.center,
          style: theme.textTheme.bodyLarge?.copyWith(
            color: theme.colorScheme.onSurfaceVariant,
            height: 1.4,
          ),
        ),
        const SizedBox(height: 24),
        for (var i = 0; i < 4; i++)
          Padding(
            padding: const EdgeInsets.only(bottom: 10),
            child: Material(
              color: theme.colorScheme.surface,
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(16),
                side: BorderSide(color: theme.colorScheme.outline),
              ),
              clipBehavior: Clip.antiAlias,
              child: ListTile(
                key: Key('starter-$i'),
                onTap: _busy ? null : () => _send(app.t('starter${i + 1}')),
                leading: Container(
                  width: 38,
                  height: 38,
                  decoration: BoxDecoration(
                    color: theme.colorScheme.primary.withValues(alpha: 0.12),
                    borderRadius: BorderRadius.circular(11),
                  ),
                  child: Icon(
                    icons[i],
                    color: theme.colorScheme.primary,
                    size: 20,
                  ),
                ),
                title: Text(
                  app.t('starter${i + 1}'),
                  style: const TextStyle(
                    fontWeight: FontWeight.w600,
                    fontSize: 15,
                  ),
                ),
                trailing: Icon(
                  Icons.north_east_rounded,
                  size: 18,
                  color: theme.colorScheme.onSurfaceVariant,
                ),
              ),
            ),
          ),
      ],
    );
  }

  Widget _thread(AppState app, ThemeData theme) {
    return ListView.builder(
      controller: _scroll,
      padding: const EdgeInsets.fromLTRB(14, 12, 14, 12),
      itemCount: _turns.length,
      itemBuilder: (context, index) {
        final turn = _turns[index];
        if (turn.fromUser) {
          return Align(
            alignment: Alignment.centerRight,
            child: Container(
              constraints: BoxConstraints(
                maxWidth: MediaQuery.sizeOf(context).width * 0.82,
              ),
              margin: const EdgeInsets.only(bottom: 12),
              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
              decoration: BoxDecoration(
                color: theme.colorScheme.primary,
                borderRadius: const BorderRadius.only(
                  topLeft: Radius.circular(18),
                  topRight: Radius.circular(18),
                  bottomLeft: Radius.circular(18),
                  bottomRight: Radius.circular(6),
                ),
              ),
              child: Text(
                turn.text,
                style: TextStyle(
                  color: theme.colorScheme.onPrimary,
                  fontSize: 15,
                  height: 1.35,
                ),
              ),
            ),
          );
        }
        return Container(
          width: double.infinity,
          margin: const EdgeInsets.only(bottom: 16),
          padding: const EdgeInsets.all(14),
          decoration: BoxDecoration(
            color: theme.colorScheme.surface,
            borderRadius: BorderRadius.circular(18),
            border: Border.all(color: theme.colorScheme.outline),
          ),
          child: turn.pending
              ? Row(
                  children: [
                    const SizedBox(
                      width: 16,
                      height: 16,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    ),
                    const SizedBox(width: 10),
                    Text(
                      app.t('thinking'),
                      style: TextStyle(
                        color: theme.colorScheme.onSurfaceVariant,
                      ),
                    ),
                  ],
                )
              : Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        const LogoMark(size: 22),
                        const SizedBox(width: 8),
                        Text(
                          'adviSU',
                          style: theme.textTheme.labelLarge?.copyWith(
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                        if (turn.answer?.verified ?? false) ...[
                          const Spacer(),
                          Icon(
                            Icons.verified_rounded,
                            size: 16,
                            color: theme.colorScheme.secondary,
                          ),
                          const SizedBox(width: 4),
                          Text(
                            app.t('verified'),
                            style: theme.textTheme.labelSmall?.copyWith(
                              letterSpacing: 0.2,
                              color: theme.colorScheme.secondary,
                            ),
                          ),
                        ],
                      ],
                    ),
                    const SizedBox(height: 10),
                    AnswerView(text: turn.text, answer: turn.answer),
                  ],
                ),
        );
      },
    );
  }

  Widget _composer(AppState app, ThemeData theme) {
    return SafeArea(
      top: false,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(12, 6, 12, 10),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.end,
          children: [
            Expanded(
              child: TextField(
                key: const Key('composer'),
                controller: _input,
                minLines: 1,
                maxLines: 5,
                textInputAction: TextInputAction.send,
                onSubmitted: _send,
                decoration: InputDecoration(
                  hintText: app.t('ask'),
                  fillColor: theme.colorScheme.surface,
                ),
              ),
            ),
            const SizedBox(width: 8),
            SizedBox(
              width: 50,
              height: 50,
              child: FilledButton(
                key: const Key('send'),
                style: FilledButton.styleFrom(
                  minimumSize: const Size(50, 50),
                  padding: EdgeInsets.zero,
                ),
                onPressed: _busy ? null : () => _send(_input.text),
                child: const Icon(Icons.arrow_upward_rounded),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
