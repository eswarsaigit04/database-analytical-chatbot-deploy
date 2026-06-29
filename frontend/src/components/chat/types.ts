export type MarkdownType =
  | "type1_plain"
  | "type2_bold_metric"
  | "type3_bold_bullets"
  | "type4_numbered_ranking"
  | "type5_table"
  | "type6_minimal_narrative"
  | "type7_sectioned"
  | string;

export interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  sql?: string;
  data?: Record<string, unknown>[];
  understanding?: string | Record<string, any>;
  query_type?: string;
  markdown_type?: MarkdownType;
  charts?: string[];
  follow_up_questions?: string[];
  streaming?: boolean;
  isError?: boolean;
  steps?: { step: string; label: string; status: "start" | "done" | "retry"; elapsed?: number;[k: string]: any }[];
  duration?: number;
  animate?: boolean;
}
