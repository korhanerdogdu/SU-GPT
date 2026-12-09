import 'dart:async';
import 'dart:convert';
import 'dart:math';

import 'package:http/http.dart' as http;
import 'package:http_parser/http_parser.dart' show MediaType;

/// Thrown for any non-2xx response. [status] 401 means the token expired (or, on
/// `/auth/continue`, that the e-mail and password don't match). [code] is the server's
/// `auth.*` key when it sent one; [message] is then already localised.
class ApiException implements Exception {
  ApiException(this.status, this.message, {this.code});
  final int status;
  final String message;
  final String? code;
  @override
  String toString() => 'ApiException($status): $message';
}

class Session {
  Session({
    required this.username,
    required this.role,
    required this.token,
    required this.expiresAt,
  });
  final String username;
  final String role;
  final String token;
  final int expiresAt;

  bool get isAdmin => role == 'admin';
  bool get isExpired =>
      expiresAt <= DateTime.now().millisecondsSinceEpoch ~/ 1000;

  factory Session.fromJson(Map<String, dynamic> json) => Session(
    username: json['username'] as String,
    role: json['role'] == 'admin' ? 'admin' : 'student',
    token: json['access_token'] as String,
    expiresAt: (json['expires_at'] as num).toInt(),
  );

  Map<String, dynamic> toJson() => {
    'username': username,
    'role': role,
    'access_token': token,
    'expires_at': expiresAt,
  };
}

class AnswerTable {
  AnswerTable({required this.title, required this.columns, required this.rows});
  final String title;
  final List<({String key, String label})> columns;
  final List<Map<String, dynamic>> rows;

  /// Parses one `structured_content.tables` entry, or returns null when it is not a usable table
  /// (no columns with a string key). A bad table drops only itself, never the whole answer;
  /// extra keys such as the web-only `view` are ignored.
  static AnswerTable? tryParse(Object? json) {
    if (json is! Map) return null;
    final rawColumns = json['columns'];
    final columns = <({String key, String label})>[
      if (rawColumns is List)
        for (final column in rawColumns)
          if (column is Map && column['key'] is String)
            (key: column['key'] as String, label: '${column['label'] ?? column['key']}'),
    ];
    if (columns.isEmpty) return null;
    final rawRows = json['rows'];
    return AnswerTable(
      title: json['title'] is String ? json['title'] as String : '',
      columns: columns,
      rows: [
        if (rawRows is List)
          for (final row in rawRows)
            if (row is Map) Map<String, dynamic>.from(row),
      ],
    );
  }
}

/// The stable answer contract shared by `/ask/` and `/ask/stream`.
class Answer {
  Answer({
    required this.text,
    required this.intent,
    required this.verified,
    this.tables = const [],
    this.crns = const [],
    this.sources = const [],
    this.kind,
    this.profileRequired = false,
    this.courseHistoryRequired = false,
  });
  final String text;
  final String intent;
  final bool verified;
  final List<AnswerTable> tables;
  final List<String> crns;

  /// Source identifiers the server attached to the answer (`sources`); shown through
  /// `describeSources` (lib/sources.dart), never verbatim.
  final List<String> sources;
  final String? kind;

  /// The server needs the program and entry term first (`profile_required`): the chat shows
  /// the program/term picker and asks the question again once it is saved.
  final bool profileRequired;

  /// The server needs the course history first (`course_history_required`): the chat offers
  /// the transcript upload (or pasting the courses) and asks again afterwards.
  final bool courseHistoryRequired;

  factory Answer.fromJson(Map<String, dynamic> json) {
    final structured = json['structured_content'];
    final confidence = json['confidence'];
    return Answer(
      text: (json['response'] ?? '') as String,
      intent: (json['intent'] ?? '') as String,
      verified: confidence is Map && confidence['status'] == 'verified',
      kind: structured is Map ? structured['kind'] as String? : null,
      profileRequired: json['profile_required'] == true,
      courseHistoryRequired: json['course_history_required'] == true,
      sources: [
        for (final source in (json['sources'] as List? ?? const []))
          ?_sourceLabel(source),
      ],
      crns: structured is Map
          ? [
              for (final crn in (structured['crns'] as List? ?? const []))
                '$crn',
            ]
          : const [],
      tables: structured is Map
          ? [
              if (structured['tables'] is List)
                for (final table in structured['tables'] as List)
                  ?AnswerTable.tryParse(table),
            ]
          : const [],
    );
  }
}

String? _sourceLabel(Object? source) {
  if (source is Map) {
    final label = source['title'] ?? source['source'] ?? source['name'];
    return label == null ? null : '$label';
  }
  final text = source == null ? '' : '$source'.trim();
  return text.isEmpty ? null : text;
}

class Usage {
  Usage({required this.limit, required this.remaining, required this.exempt});
  final int limit;
  final int remaining;
  final bool exempt;
  double get usedFraction => limit <= 0 ? 0 : (limit - remaining) / limit;

  factory Usage.fromJson(Map<String, dynamic> json) => Usage(
    limit: (json['limit'] as num? ?? 0).toInt(),
    remaining: (json['remaining'] as num? ?? 0).toInt(),
    exempt: json['exempt'] == true,
  );
}

class Course {
  Course({
    required this.id,
    required this.code,
    required this.title,
    required this.suCredits,
    this.grade,
  });
  final String id;
  final String code;
  final String title;
  final num suCredits;
  final String? grade;

  factory Course.fromJson(Map<String, dynamic> json) => Course(
    id: json['id'] as String,
    code: (json['code'] ?? '') as String,
    title: (json['title'] ?? '') as String,
    suCredits: (json['su_credits'] as num?) ?? 0,
    grade: json['grade'] as String?,
  );
}

class Curriculum {
  Curriculum({
    required this.program,
    required this.degreeCode,
    required this.term,
    required this.label,
    this.programName = '',
    this.totalSu,
  });
  final String program;

  /// The registry's own (English) program name; see `programDisplayName` for display.
  final String programName;
  final String degreeCode;
  final String term;
  final String label;
  final num? totalSu;

  factory Curriculum.fromJson(Map<String, dynamic> json) => Curriculum(
    program: json['program'] as String,
    degreeCode: (json['degree_code'] ?? '') as String,
    term: json['curriculum_term'] as String,
    label: (json['admit_term_label'] ?? json['curriculum_term']) as String,
    programName: (json['program_name'] ?? '') as String,
    totalSu: json['total_min_su_credits'] as num?,
  );
}

class Profile {
  Profile({this.major, this.curriculumTerm, this.academicYear});
  final String? major;
  final String? curriculumTerm;
  final int? academicYear;
  bool get isComplete =>
      (major ?? '').isNotEmpty && (curriculumTerm ?? '').isNotEmpty;

  factory Profile.fromJson(Map<String, dynamic> json) => Profile(
    major: json['major'] as String?,
    curriculumTerm: json['curriculum_term'] as String?,
    academicYear: (json['academic_year'] as num?)?.toInt(),
  );
}

class AuditCategory {
  AuditCategory({
    required this.name,
    required this.completed,
    this.required,
    this.remaining,
  });
  final String name;
  final num completed;
  final num? required;
  final num? remaining;
}

class DegreeAudit {
  DegreeAudit({
    required this.status,
    required this.reliability,
    this.completedSu,
    this.totalSu,
    this.categories = const [],
    this.missingRequired = const [],
    this.message,
  });
  final String status;
  final String reliability;
  final num? completedSu;
  final num? totalSu;
  final List<AuditCategory> categories;
  final List<String> missingRequired;
  final String? message;

  bool get available => reliability != 'unavailable' && totalSu != null;
  double get fraction => (totalSu == null || totalSu == 0)
      ? 0
      : ((completedSu ?? 0) / totalSu!).clamp(0, 1).toDouble();

  factory DegreeAudit.fromJson(Map<String, dynamic> json) => DegreeAudit(
    status: (json['status'] ?? '') as String,
    reliability: (json['reliability'] ?? '') as String,
    completedSu: json['completed_su_credits'] as num?,
    totalSu: json['total_min_su_credits'] as num?,
    message: json['message'] as String?,
    missingRequired: [
      for (final code
          in (json['missing_required_courses'] as List? ?? const []))
        '$code',
    ],
    categories: [
      for (final row in (json['categories'] as List? ?? const []))
        AuditCategory(
          name: '${row['category']}'.replaceAll('_', ' '),
          completed: (row['completed_su_credits'] as num?) ?? 0,
          required: row['required_su_credits'] as num?,
          remaining: row['remaining_su_credits'] as num?,
        ),
    ],
  );
}

/// What `POST /users/{u}/transcript` applied: recognised course codes are already saved to the
/// course history by the server; nothing else needs to be sent.
class TranscriptUpload {
  TranscriptUpload({required this.matched, required this.unmatched});
  final List<String> matched;
  final List<String> unmatched;

  factory TranscriptUpload.fromJson(Map<String, dynamic> json) =>
      TranscriptUpload(
        matched: [
          for (final code in (json['matched_course_codes'] as List? ?? const []))
            '$code',
        ],
        unmatched: [
          for (final code
              in (json['unmatched_course_codes'] as List? ?? const []))
            '$code',
        ],
      );
}

class ConversationSummary {
  ConversationSummary({required this.sessionId, required this.title});
  final String sessionId;
  final String title;
}

/// Pipeline stages `/ask/stream` reports in `status` events (server/modules/pipeline_progress.py),
/// in pipeline order. Each has a `step.<id>` label in the interface catalogue.
const progressStages = [
  'understand',
  'profile',
  'credits',
  'plan',
  'schedule',
  'gpa',
  'major',
  'search',
  'rank',
  'write',
  'check',
];

/// States of a `status` event: a stage starts (`active`) and later finishes (`done`), or, when
/// the question ends without an answer, is closed as `incomplete` (additive; never ticked).
const progressStates = ['active', 'done', 'incomplete'];

/// Thrown by [ApiClient.askStream] when the student stopped the answer.
class AskCancelled implements Exception {
  const AskCancelled();
  @override
  String toString() => 'AskCancelled';
}

String newSessionId() {
  final random = Random.secure();
  return 'm-${List.generate(16, (_) => random.nextInt(16).toRadixString(16)).join()}';
}

/// Thin client for the adviSU FastAPI backend. The same endpoints the web app uses; no
/// mobile-specific server code exists.
class ApiClient {
  ApiClient({required this.baseUrl, http.Client? client, this.token})
    : _http = client ?? http.Client();

  final String baseUrl;
  final http.Client _http;
  String? token;

  Uri _uri(String path, [Map<String, String>? query]) =>
      Uri.parse('$baseUrl$path').replace(queryParameters: query);

  Map<String, String> get _headers => {
    'Accept': 'application/json',
    if (token != null) 'Authorization': 'Bearer $token',
  };

  dynamic _decode(http.Response response) {
    final body = response.bodyBytes.isEmpty
        ? null
        : jsonDecode(utf8.decode(response.bodyBytes));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      final detail = body is Map
          ? (body['detail'] ?? body['error'] ?? body['message'])
          : null;
      if (detail is Map && detail['message'] is String) {
        throw ApiException(
          response.statusCode,
          detail['message'] as String,
          code: detail['code'] as String?,
        );
      }
      throw ApiException(
        response.statusCode,
        detail is String ? detail : 'Request failed',
      );
    }
    return body;
  }

  Future<dynamic> _get(String path, [Map<String, String>? query]) async =>
      _decode(await _http.get(_uri(path, query), headers: _headers));

  Future<dynamic> _put(String path, Object body) async => _decode(
    await _http.put(
      _uri(path),
      headers: {..._headers, 'Content-Type': 'application/json'},
      body: jsonEncode(body),
    ),
  );

  Future<Session> login(String username, String password) async {
    final response = await _http.post(
      _uri('/auth/login'),
      headers: {'Content-Type': 'application/json'},
      body: jsonEncode({'username': username, 'password': password}),
    );
    final session = Session.fromJson(
      Map<String, dynamic>.from(_decode(response) as Map),
    );
    token = session.token;
    return session;
  }

  /// The one sign-in/sign-up step: signs an existing account in or creates it.
  Future<({Session session, bool created})> continueWithEmail(
    String identifier,
    String password, {
    required String language,
  }) async {
    final response = await _http.post(
      _uri('/auth/continue'),
      headers: {'Content-Type': 'application/json'},
      body: jsonEncode({
        'identifier': identifier,
        'password': password,
        'language': language,
      }),
    );
    final json = Map<String, dynamic>.from(_decode(response) as Map);
    final session = Session.fromJson(json);
    token = session.token;
    return (session: session, created: json['created'] == true);
  }

  Future<Answer> ask({
    required String username,
    required String question,
    required String sessionId,
  }) async {
    final request = http.MultipartRequest('POST', _uri('/ask/'))
      ..headers.addAll(_headers)
      ..fields.addAll({
        'question': question,
        'session_id': sessionId,
        'username': username,
      });
    final response = await http.Response.fromStream(await _http.send(request));
    return Answer.fromJson(Map<String, dynamic>.from(_decode(response) as Map));
  }

  /// The same contract as [ask], over `/ask/stream` (NDJSON: zero or more `status` events,
  /// one `metadata` event, then `token` events, then `done`). [onToken] receives each text
  /// delta as it arrives; the returned [Answer] carries the full text and metadata. A server
  /// that answers with a plain JSON body (for example an early refusal) is handled like [ask].
  ///
  /// [onStatus] receives the server's real pipeline progress, `(stage, state)` with a stage
  /// from [progressStages] and a state from [progressStates]; anything else is ignored so a
  /// newer server cannot break an older client. An `error` event with code `pipeline_error`
  /// or `http_<status>` throws [ApiException]; `stream_deadline` keeps what arrived.
  ///
  /// When [cancel] completes (the Stop button), the request is aborted and the stream
  /// subscription cancelled, which closes the connection; the server then stops preparing the
  /// answer. The call throws [AskCancelled]; text already delivered to [onToken] stays with
  /// the caller.
  Future<Answer> askStream({
    required String username,
    required String question,
    required String sessionId,
    required void Function(String delta) onToken,
    void Function(String stage, String state)? onStatus,
    Future<void>? cancel,
  }) async {
    var cancelled = false;
    cancel?.then((_) => cancelled = true);
    final request = http.AbortableMultipartRequest('POST', _uri('/ask/stream'), abortTrigger: cancel)
      ..headers.addAll({
        ..._headers,
        'Accept': 'application/x-ndjson, application/json',
      })
      ..fields.addAll({
        'question': question,
        'session_id': sessionId,
        'username': username,
      });
    final http.StreamedResponse response;
    try {
      response = await _http.send(request);
    } on http.RequestAbortedException {
      throw const AskCancelled();
    }
    if (cancelled) throw const AskCancelled();
    final type = response.headers['content-type'] ?? '';
    if (response.statusCode < 200 ||
        response.statusCode >= 300 ||
        !type.contains('ndjson')) {
      final full = await http.Response.fromStream(response);
      return Answer.fromJson(Map<String, dynamic>.from(_decode(full) as Map));
    }
    var metadata = <String, dynamic>{};
    final text = StringBuffer();
    final lines = response.stream
        .transform(utf8.decoder)
        .transform(const LineSplitter());
    final finished = Completer<void>();
    late final StreamSubscription<String> subscription;
    void fail(Object error) {
      if (!finished.isCompleted) finished.completeError(error);
    }

    subscription = lines.listen(
      (line) {
        try {
          _applyStreamLine(line, text, (data) => metadata = data, onToken, onStatus);
        } catch (error) {
          subscription.cancel();
          fail(error);
        }
      },
      onError: (Object error) => fail(cancelled ? const AskCancelled() : error),
      onDone: () {
        if (!finished.isCompleted) finished.complete();
      },
      cancelOnError: true,
    );
    cancel?.then((_) {
      subscription.cancel();
      fail(const AskCancelled());
    });
    await finished.future;
    return Answer.fromJson({...metadata, 'response': text.toString()});
  }

  /// One NDJSON line of `/ask/stream`.
  void _applyStreamLine(
    String line,
    StringBuffer text,
    void Function(Map<String, dynamic>) onMetadata,
    void Function(String delta) onToken,
    void Function(String stage, String state)? onStatus,
  ) {
    if (line.trim().isEmpty) return;
    final event = jsonDecode(line);
    if (event is! Map) return;
    switch (event['type']) {
      case 'metadata':
        if (event['data'] is Map) {
          onMetadata(Map<String, dynamic>.from(event['data'] as Map));
        }
      case 'token':
        final delta = '${event['text'] ?? ''}';
        if (delta.isEmpty) return;
        text.write(delta);
        onToken(delta);
      case 'status':
        final stage = event['stage'];
        final state = event['state'];
        if (progressStages.contains(stage) && progressStates.contains(state)) {
          onStatus?.call(stage as String, state as String);
        }
      case 'error':
        final code = '${event['code'] ?? ''}';
        if (code == 'pipeline_error' || code.startsWith('http_')) {
          final status = code.startsWith('http_') ? int.tryParse(code.substring(5)) : null;
          throw ApiException(status ?? 500, 'Request failed', code: code);
        }
        // `stream_deadline`: the server stops replaying at its deadline; keep what arrived.
        break;
    }
  }

  Future<Usage> usage(String username) async => Usage.fromJson(
    Map<String, dynamic>.from(
      await _get('/users/${Uri.encodeComponent(username)}/usage') as Map,
    ),
  );

  Future<List<ConversationSummary>> conversations(String username) async {
    final data = await _get(
      '/users/${Uri.encodeComponent(username)}/conversations',
    ) as Map;
    return [
      for (final row in (data['conversations'] as List? ?? const []))
        ConversationSummary(
          sessionId: row['session_id'] as String,
          title: (row['title'] ?? '') as String,
        ),
    ];
  }

  /// Returns `(role, content)` pairs of a stored conversation.
  Future<List<({bool fromUser, String text})>> conversation(
    String sessionId,
  ) async {
    final data =
        await _get('/conversations/${Uri.encodeComponent(sessionId)}') as Map;
    return [
      for (final message in (data['messages'] as List? ?? const []))
        (
          fromUser: message['role'] == 'user',
          text: '${message['content'] ?? ''}',
        ),
    ];
  }

  Future<Profile> profile(String username) async {
    final data =
        await _get('/users/${Uri.encodeComponent(username)}/profile') as Map;
    return Profile.fromJson(
      Map<String, dynamic>.from((data['profile'] ?? data) as Map),
    );
  }

  /// Saves program and curriculum term. [setAcademicYear] false leaves the stored academic
  /// year untouched (the chat onboarding does not ask for it).
  Future<Profile> saveProfile(
    String username, {
    required Curriculum curriculum,
    int? academicYear,
    bool setAcademicYear = true,
  }) async {
    final data = await _put('/users/${Uri.encodeComponent(username)}/profile', {
      'major': curriculum.program,
      'degree_code': curriculum.degreeCode,
      'admission_term': curriculum.term,
      'curriculum_term': curriculum.term,
      if (setAcademicYear) 'academic_year': academicYear,
    }) as Map;
    return Profile.fromJson(Map<String, dynamic>.from(data['profile'] as Map));
  }

  /// Uploads an official transcript PDF (the same multipart `file` field as the web). The
  /// server parses it and applies every recognised course to the course history at once.
  Future<TranscriptUpload> uploadTranscript(
    String username, {
    required String filename,
    required List<int> bytes,
  }) async {
    final request =
        http.MultipartRequest(
            'POST',
            _uri('/users/${Uri.encodeComponent(username)}/transcript'),
          )
          ..headers.addAll(_headers)
          ..files.add(
            http.MultipartFile.fromBytes(
              'file',
              bytes,
              filename: filename,
              contentType: MediaType('application', 'pdf'),
            ),
          );
    final response = await http.Response.fromStream(await _http.send(request));
    return TranscriptUpload.fromJson(
      Map<String, dynamic>.from(_decode(response) as Map),
    );
  }

  Future<List<Curriculum>> curricula() async {
    final data = await _get('/curricula/') as Map;
    return [
      for (final row in (data['majors'] as List? ?? const []))
        Curriculum.fromJson(Map<String, dynamic>.from(row as Map)),
    ];
  }

  Future<DegreeAudit> degreeAudit(String username) async =>
      DegreeAudit.fromJson(
        Map<String, dynamic>.from(
          await _get('/users/${Uri.encodeComponent(username)}/degree-audit')
              as Map,
        ),
      );

  Future<List<Course>> searchCourses(String query) async {
    final data =
        await _get('/courses/', {'search': query, 'limit': '25'}) as Map;
    return [
      for (final row in (data['courses'] as List? ?? const []))
        Course.fromJson(Map<String, dynamic>.from(row as Map)),
    ];
  }

  Future<List<Course>> userCourses(String username) async {
    final data =
        await _get('/users/${Uri.encodeComponent(username)}/courses') as Map;
    return [
      for (final row in (data['courses'] as List? ?? const []))
        Course.fromJson(Map<String, dynamic>.from(row as Map)),
    ];
  }

  Future<List<Course>> saveUserCourses(
    String username,
    List<Course> courses,
  ) async {
    final data = await _put('/users/${Uri.encodeComponent(username)}/courses', {
      'course_ids': [for (final course in courses) course.id],
      'statuses': {for (final course in courses) course.id: 'completed'},
      'grades': {
        for (final course in courses)
          if (course.grade != null) course.id: course.grade,
      },
    }) as Map;
    return [
      for (final row in (data['courses'] as List? ?? const []))
        Course.fromJson(Map<String, dynamic>.from(row as Map)),
    ];
  }

  Future<double?> gpa(String username) async {
    final data =
        await _get('/users/${Uri.encodeComponent(username)}/gpa') as Map;
    return (data['gpa'] as num?)?.toDouble();
  }
}
