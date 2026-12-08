// Structured content captured from the local API (tool and audit output, no private data).
import type { StructuredContent } from "@/lib/api";

export const whatIfContent = {
  "kind": "academic_tool",
  "tool": "whatif_add_courses",
  "tables": [
    {
      "id": "academic-tool-whatif_add_courses",
      "title": "Önce / sonra",
      "columns": [
        {
          "key": "c0",
          "label": "Koşul"
        },
        {
          "key": "c1",
          "label": "Şimdi"
        },
        {
          "key": "c2",
          "label": "Dersi geçersem"
        },
        {
          "key": "c3",
          "label": "Kalan"
        }
      ],
      "rows": [
        {
          "c0": "Üniversite dersleri",
          "c1": "22/41 SU",
          "c2": "22/41 SU",
          "c3": "19 SU"
        },
        {
          "c0": "Bölüm zorunlu dersleri",
          "c1": "6/29 SU",
          "c2": "9/29 SU",
          "c3": "20 SU"
        },
        {
          "c0": "Çekirdek seçmeliler",
          "c1": "0/31 SU",
          "c2": "0/31 SU",
          "c3": "31 SU"
        },
        {
          "c0": "Alan seçmelileri",
          "c1": "0/9 SU",
          "c2": "0/9 SU",
          "c3": "9 SU"
        },
        {
          "c0": "Serbest seçmeliler",
          "c1": "0/15 SU",
          "c2": "0/15 SU",
          "c3": "15 SU"
        },
        {
          "c0": "Mühendislik (ECTS)",
          "c1": "17/90",
          "c2": "22/90",
          "c3": "68 ECTS"
        },
        {
          "c0": "Temel bilim (ECTS)",
          "c1": "24/60",
          "c2": "25/60",
          "c3": "35 ECTS"
        }
      ],
      "exportable": true
    }
  ],
  "view": {
    "type": "whatif",
    "headline": "CS 300 dersini geçersen toplam SU kredin 28 → 31 olur (+3 SU); mezuniyete 94 SU kalır.",
    "courses": [
      {
        "code": "CS 300",
        "name": "Data Structures",
        "su_credits": 3,
        "counted_in": "required_courses",
        "counted_in_label": "Bölüm zorunlu dersleri",
        "basic_science_ects": null,
        "engineering_ects": null,
        "prerequisites_missing": []
      }
    ],
    "rows": [
      {
        "key": "total",
        "label": "Toplam SU kredisi",
        "unit": "SU",
        "before": 28,
        "after": 31,
        "required": 125,
        "remaining_after": 94,
        "total": true,
        "delta": 3
      },
      {
        "key": "university_courses",
        "label": "Üniversite dersleri",
        "unit": "SU",
        "before": 22,
        "after": 22,
        "required": 41,
        "remaining_after": 19,
        "delta": 0
      },
      {
        "key": "required_courses",
        "label": "Bölüm zorunlu dersleri",
        "unit": "SU",
        "before": 6,
        "after": 9,
        "required": 29,
        "remaining_after": 20,
        "delta": 3
      },
      {
        "key": "core_electives",
        "label": "Çekirdek seçmeliler",
        "unit": "SU",
        "before": 0,
        "after": 0,
        "required": 31,
        "remaining_after": 31,
        "delta": 0
      },
      {
        "key": "area_electives",
        "label": "Alan seçmelileri",
        "unit": "SU",
        "before": 0,
        "after": 0,
        "required": 9,
        "remaining_after": 9,
        "delta": 0
      },
      {
        "key": "free_electives",
        "label": "Serbest seçmeliler",
        "unit": "SU",
        "before": 0,
        "after": 0,
        "required": 15,
        "remaining_after": 15,
        "delta": 0
      },
      {
        "key": "engineering_ects",
        "label": "Mühendislik",
        "unit": "ECTS",
        "before": 17,
        "after": 22,
        "required": 90,
        "remaining_after": 68,
        "delta": 5
      },
      {
        "key": "basic_science_ects",
        "label": "Temel bilim",
        "unit": "ECTS",
        "before": 24,
        "after": 25,
        "required": 60,
        "remaining_after": 35,
        "delta": 1
      }
    ],
    "counted_su": {
      "Bölüm zorunlu dersleri": 3
    },
    "assumption": "Varsayım: ders geçilmiş sayılır (not ortalaması hesaplanmaz), krediler resmî katalogdan, sayılacağı kategori programının mezuniyet kurallarından gelir. Ders geçmişin değiştirilmedi.",
    "context": {
      "program": "CS",
      "curriculum_term": "202301",
      "label": "CS · 2023-2024 Güz müfredatı",
      "url": "https://www.sabanciuniv.edu/en/prospective-students/degree-detail?SU_DEGREE.p_degree_detail?P_TERM=202301&P_PROGRAM=BSCS&P_SUBMIT=&P_LANG=EN&P_LEVEL=UG"
    }
  }
} as StructuredContent;

export const whatIfResponse = "**CS 300** dersini aldığını varsayarsak:\n- Toplam SU kredin 28 → 31 olur; mezuniyete 94 SU kredi kalır (125 gerekli).\n- CS 300 (3 SU) **Bölüm zorunlu dersleri** içinde sayılır.\n_Varsayım: ders geçilmiş sayılır (not ortalaması hesaplanmaz), krediler resmî katalogdan, sayılacağı kategori programının mezuniyet kurallarından gelir. Ders geçmişin değiştirilmedi._";

export const compareContent = {
  "kind": "academic_tool",
  "tool": "compare_courses",
  "tables": [
    {
      "id": "academic-tool-compare_courses",
      "title": "Karşılaştırma",
      "columns": [
        {
          "key": "c0",
          "label": "Ders"
        },
        {
          "key": "c1",
          "label": "SU kredi"
        },
        {
          "key": "c2",
          "label": "Sayıldığı yer"
        },
        {
          "key": "c3",
          "label": "Kapanan açık (SU)"
        },
        {
          "key": "c4",
          "label": "Temel bilim ECTS"
        },
        {
          "key": "c5",
          "label": "Mühendislik ECTS"
        },
        {
          "key": "c6",
          "label": "Önkoşul"
        }
      ],
      "rows": [
        {
          "c0": "MATH 306",
          "c1": "3",
          "c2": "Çekirdek seçmeliler",
          "c3": "3",
          "c4": "6",
          "c5": "0",
          "c6": "önce MATH 203"
        },
        {
          "c0": "ENS 208",
          "c1": "3",
          "c2": "Alan seçmelileri",
          "c3": "3",
          "c4": "0",
          "c5": "6",
          "c6": "uygun"
        }
      ],
      "exportable": true
    }
  ],
  "view": {
    "type": "compare",
    "headline": "MATH 306 ile ENS 208 toplam mezuniyet açığını aynı miktarda kapatıyor (3 SU kredi); fark, sayıldıkları yerde ve önkoşullarda.",
    "courses": [
      {
        "code": "MATH 306",
        "name": "Statistical Modelling",
        "su_credits": 3,
        "counted_in": "core_electives",
        "counted_in_label": "Çekirdek seçmeliler",
        "gap_closed_su": 3,
        "basic_science_ects": 6,
        "engineering_ects": 0,
        "prerequisites_missing": [
          "MATH 203"
        ],
        "prerequisites_text": "önce MATH 203"
      },
      {
        "code": "ENS 208",
        "name": "Introduction to Industrial Engineering",
        "su_credits": 3,
        "counted_in": "area_electives",
        "counted_in_label": "Alan seçmelileri",
        "gap_closed_su": 3,
        "basic_science_ects": 0,
        "engineering_ects": 6,
        "prerequisites_missing": [],
        "prerequisites_text": "uygun"
      }
    ],
    "assumption": "Varsayım: ders geçilmiş sayılır (not ortalaması hesaplanmaz), krediler resmî katalogdan, sayılacağı kategori programının mezuniyet kurallarından gelir. Ders geçmişin değiştirilmedi.",
    "context": {
      "program": "CS",
      "curriculum_term": "202301",
      "label": "CS · 2023-2024 Güz müfredatı",
      "url": "https://www.sabanciuniv.edu/en/prospective-students/degree-detail?SU_DEGREE.p_degree_detail?P_TERM=202301&P_PROGRAM=BSCS&P_SUBMIT=&P_LANG=EN&P_LEVEL=UG"
    }
  }
} as StructuredContent;

export const compareResponse = "MATH 306 ile ENS 208 toplam mezuniyet açığını aynı miktarda kapatıyor (3 SU kredi); fark, sayıldıkları yerde ve önkoşullarda:\n- MATH 306: Çekirdek seçmeliler, 6 temel bilim ECTS; önkoşul: önce MATH 203\n- ENS 208: Alan seçmelileri, 6 mühendislik ECTS; önkoşul: uygun\n_Varsayım: ders geçilmiş sayılır (not ortalaması hesaplanmaz), krediler resmî katalogdan, sayılacağı kategori programının mezuniyet kurallarından gelir. Ders geçmişin değiştirilmedi._";

export const auditContent = {
  "kind": "degree_audit",
  "status": "incomplete",
  "headline": {
    "completed_su_credits": 28,
    "total_min_su_credits": 125,
    "remaining_su_credits": 97
  },
  "tables": [
    {
      "id": "degree-audit-su",
      "title": "Mezuniyet Kategori Dağılımı",
      "columns": [
        {
          "key": "category",
          "label": "Kategori"
        },
        {
          "key": "completed",
          "label": "Tamamlanan"
        },
        {
          "key": "required",
          "label": "Gerekli"
        },
        {
          "key": "remaining",
          "label": "Kalan"
        },
        {
          "key": "courses",
          "label": "Sayılan dersler"
        }
      ],
      "rows": [
        {
          "category": "Üniversite dersleri",
          "completed": 22,
          "required": 41,
          "remaining": 19,
          "courses": "HIST 191, IF 100, MATH 101, MATH 102, NS 101, NS 102, SPS 101"
        },
        {
          "category": "Bölüm zorunlu dersleri",
          "completed": 6,
          "required": 29,
          "remaining": 23,
          "courses": "CS 201, CS 204"
        },
        {
          "category": "Çekirdek seçmeliler",
          "completed": 0,
          "required": 31,
          "remaining": 31,
          "courses": ""
        },
        {
          "category": "Alan seçmelileri",
          "completed": 0,
          "required": 9,
          "remaining": 9,
          "courses": ""
        },
        {
          "category": "Serbest seçmeliler",
          "completed": 0,
          "required": 15,
          "remaining": 15,
          "courses": ""
        }
      ],
      "exportable": true
    },
    {
      "id": "degree-audit-ects",
      "title": "ECTS Koşulları",
      "columns": [
        {
          "key": "category",
          "label": "Kategori"
        },
        {
          "key": "completed",
          "label": "Tamamlanan"
        },
        {
          "key": "required",
          "label": "Gerekli"
        },
        {
          "key": "remaining",
          "label": "Kalan"
        }
      ],
      "rows": [
        {
          "category": "Mühendislik ECTS",
          "completed": 17,
          "required": 90,
          "remaining": 73
        },
        {
          "category": "Temel bilim ECTS",
          "completed": 24,
          "required": 60,
          "remaining": 36
        }
      ],
      "exportable": true
    },
    {
      "id": "degree-audit-faculty",
      "title": "Fakülte Dersleri (ders sayısı)",
      "columns": [
        {
          "key": "constraint",
          "label": "Koşul"
        },
        {
          "key": "completed",
          "label": "Tamamlanan"
        },
        {
          "key": "required",
          "label": "Gerekli"
        },
        {
          "key": "status",
          "label": "Durum"
        },
        {
          "key": "courses",
          "label": "Sayılan dersler"
        }
      ],
      "rows": [
        {
          "constraint": "Fakülte dersi (toplam)",
          "completed": 2,
          "required": 5,
          "status": "Eksik",
          "courses": "CS 201, CS 204"
        },
        {
          "constraint": "MATH kodlu",
          "completed": 0,
          "required": 2,
          "status": "Eksik",
          "courses": ""
        },
        {
          "constraint": "FENS",
          "completed": 2,
          "required": 3,
          "status": "Eksik",
          "courses": "CS 201, CS 204"
        }
      ],
      "exportable": true
    }
  ],
  "missing_required_courses": [
    "CS 300",
    "CS 301",
    "CS 395",
    "ENS 491",
    "ENS 492",
    "MATH 203",
    "MATH 204",
    "MATH 201 / MATH 212",
    "CS 303 / EE 321"
  ],
  "missing_required_groups": [
    {
      "label": "MATH 201 / MATH 212",
      "options": [
        [
          "MATH 201"
        ],
        [
          "MATH 212"
        ]
      ],
      "still_needed": []
    },
    {
      "label": "CS 303 / EE 321",
      "options": [
        [
          "CS 303"
        ],
        [
          "EE 321"
        ]
      ],
      "still_needed": []
    }
  ],
  "warnings": [],
  "context": {
    "program": "CS",
    "curriculum_term": "202301",
    "label": "CS · 2023-2024 Güz müfredatı",
    "url": "https://www.sabanciuniv.edu/en/prospective-students/degree-detail?SU_DEGREE.p_degree_detail?P_TERM=202301&P_PROGRAM=BSCS&P_SUBMIT=&P_LANG=EN&P_LEVEL=UG"
  }
} as StructuredContent;

export const auditResponse = "**Mezuniyet durumu:** 28/125 SU tamamlandı; 97 SU kaldı.\n\n## Kısa Özet\n\nGerekli 125 SU kredisinin 28 SU’sunu tamamladın; 97 SU kredisi kaldı. Mezuniyet koşullarının tamamı henüz karşılanmadı.";
