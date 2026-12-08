/// Plain-language names for the sources the server reports with an answer (mirrors the web's
/// `frontend/src/lib/sources.ts`; keep the two in step).
///
/// The server's `sources` are stable technical identifiers (file paths, engine names) that the
/// citation checks rely on, so they are never changed on the wire. The student sees what each one
/// actually is: "CS mezuniyet koşulları (2023-2024 girişliler)", not
/// `degree_requirements/CS/202301.jsonl` or "Deterministic degree audit".
library;

class _Labels {
  const _Labels({
    required this.audit,
    required this.gpa,
    required this.planner,
    required this.pools,
    required this.savedSchedule,
    required this.schedule,
    required this.scheduleAny,
    required this.catalog,
    required this.syllabi,
    required this.syllabiAny,
    required this.requirements,
    required this.minor,
    required this.suggested,
    required this.suggestedAny,
    required this.faculty,
    required this.document,
  });
  final String audit;
  final String gpa;
  final String planner;
  final String pools;
  final String savedSchedule;
  final String Function(String term) schedule;
  final String scheduleAny;
  final String catalog;
  final String Function(String term) syllabi;
  final String syllabiAny;
  final String Function(String program, String term) requirements;
  final String Function(String code, String term) minor;
  final String Function(String program) suggested;
  final String suggestedAny;
  final String faculty;
  final String Function(String name) document;
}

final _tr = _Labels(
  audit: 'Ders geçmişin ve bölümünün mezuniyet koşulları',
  gpa: 'Ders geçmişindeki notların',
  planner: 'Bulunduğun döneme göre ders planı',
  pools: 'Bölümünün müfredatındaki ders havuzları',
  savedSchedule: 'Kayıtlı haftalık programın',
  schedule: (term) => '$term resmî ders programı',
  scheduleAny: 'Resmî ders programı',
  catalog: 'Sabancı ders kataloğu',
  syllabi: (term) => '$term ders izlenceleri (syllabus)',
  syllabiAny: 'Ders izlenceleri (syllabus)',
  requirements: (program, term) => '$program mezuniyet koşulları ($term girişliler)',
  minor: (code, term) => '$code yan dal koşulları ($term)',
  suggested: (program) => '$program için önerilen ders planı',
  suggestedAny: 'Bölümün önerdiği ders planı',
  faculty: 'Öğretim üyesi sayfaları',
  document: (name) => 'Belge: $name',
);

final _en = _Labels(
  audit: "Your course history and your program's graduation requirements",
  gpa: 'The grades in your course history',
  planner: 'Course plan for your current semester',
  pools: "Your program's course pools",
  savedSchedule: 'Your saved weekly schedule',
  schedule: (term) => '$term official class schedule',
  scheduleAny: 'Official class schedule',
  catalog: 'Sabancı course catalogue',
  syllabi: (term) => '$term course syllabi',
  syllabiAny: 'Course syllabi',
  requirements: (program, term) => '$program graduation requirements (entry $term)',
  minor: (code, term) => '$code minor requirements ($term)',
  suggested: (program) => 'Suggested course plan for $program',
  suggestedAny: "Your department's suggested course plan",
  faculty: 'Faculty pages',
  document: (name) => 'Document: $name',
);

/// "202301" → "2023-2024 Güz" / "Fall 2023-2024" (Sabancı term codes: 01 fall, 02 spring, 03 summer).
String termLabel(String code, String locale) {
  final match = RegExp(r'^(\d{4})(0[123])$').firstMatch(code);
  if (match == null) return code;
  final year = int.parse(match[1]!);
  final span = '$year-${year + 1}';
  final tr = locale == 'tr';
  final season = switch (match[2]) {
    '01' => tr ? 'Güz' : 'Fall',
    '02' => tr ? 'Bahar' : 'Spring',
    _ => tr ? 'Yaz' : 'Summer',
  };
  return tr ? '$span $season' : '$season $span';
}

/// Entry cohort: "202301" → "2023-2024".
String _cohort(String code) {
  final match = RegExp(r'^(\d{4})0[123]$').firstMatch(code);
  return match == null ? code : '${match[1]}-${int.parse(match[1]!) + 1}';
}

final _extension = RegExp(r'\.(pdf|docx?|xlsx?|pptx?|jsonl?|html?|csv|txt)(?=$|[_\s-])', caseSensitive: false);
final _documentLike = RegExp(r'\.(pdf|docx?|xlsx?|pptx?|jsonl?|html?|csv|txt)\b', caseSensitive: false);

String _readableName(String raw) {
  final base = raw.split('/').last;
  return base
      .replaceAll(_extension, '')
      .replaceAll(RegExp(r'[_-]+'), ' ')
      .replaceAll(RegExp(r'\s+'), ' ')
      .trim();
}

String describeSource(String source, String locale) {
  final labels = locale == 'tr' ? _tr : _en;
  // Location suffixes ("…, page 3") add nothing a student can use.
  final value = source.split(',').first.trim();
  final lower = value.toLowerCase();

  if (lower.contains('degree audit')) return labels.audit;
  if (lower.contains('gpa')) return labels.gpa;
  if (lower.contains('category course finder')) return labels.pools;
  if (lower.contains('academic-stage planner') || lower.contains('planner')) return labels.planner;
  if (lower.contains('saved weekly schedule')) return labels.savedSchedule;
  if (lower.contains('course schedule') || lower.contains('suis')) return labels.scheduleAny;
  if (lower.contains('faculty_profiles')) return labels.faculty;
  if (lower.contains('course_catalog')) return labels.catalog;

  var match = RegExp(r'schedule/(\d{6})').firstMatch(value);
  if (match != null) return labels.schedule(termLabel(match[1]!, locale));
  match = RegExp(r'syllabi/(\d{6})').firstMatch(value) ??
      RegExp(r'raw/(\d{6})/\d+/.*\.html?$', caseSensitive: false).firstMatch(value);
  if (match != null) return labels.syllabi(termLabel(match[1]!, locale));
  if (lower.contains('syllab')) return labels.syllabiAny;
  match = RegExp(r'degree_requirements/([A-Z0-9-]+)/(\d{6})', caseSensitive: false).firstMatch(value);
  if (match != null) return labels.requirements(match[1]!.toUpperCase(), _cohort(match[2]!));
  match = RegExp(r'minors/([A-Z0-9-]+?)(?:-MINOR)?/(\d{6})', caseSensitive: false).firstMatch(value);
  if (match != null) return labels.minor(match[1]!.toUpperCase(), _cohort(match[2]!));
  match = RegExp(r'suggested_programs/([A-Z0-9]+)/', caseSensitive: false).firstMatch(value);
  if (match != null && match[1]!.toLowerCase() != 'sources') return labels.suggested(match[1]!.toUpperCase());
  match = RegExp(r'^([a-z]{2,5})[_-](?:sample ?programs|suggested)', caseSensitive: false)
      .firstMatch(value.split('/').last);
  if (match != null) return labels.suggested(match[1]!.toUpperCase());
  if (lower.contains('suggested') || lower.contains('sampleprogram')) return labels.suggestedAny;
  if (_documentLike.hasMatch(value)) return labels.document(_readableName(value));
  return value;
}

/// Friendly, de-duplicated source names in the order the server gave them.
List<String> describeSources(List<String> sources, String locale) {
  final seen = <String>{};
  final out = <String>[];
  for (final source in sources) {
    final label = describeSource(source, locale);
    if (label.isNotEmpty && seen.add(label)) out.add(label);
  }
  return out;
}
