import client from './client'

export interface CalcSubmitResponse {
  submission_id: string
  status: string
  message: string
}

export interface PendingReviewItem {
  submission_id: string
  designer_name: string
  calc_title: string
  submitted_at: string
  pre_review: {
    total_score: number
    full_score: number
    needs_review_count: number
  }
  issue_tags: Array<{ tag: string; hit_count: number; total_count?: number; item_nos?: number[]; suggestion?: string }>
}

export interface ReviewDetail {
  submission_id: string
  status: string
  designer_id: string
  pre_review_summary: {
    total_score: number
    full_score: number
    by_question: Array<{
      item_id: string
      item_no: number
      item_type: string
      full_score: number
      score: number
      content?: string
      designer_input: string
      expected_value?: string
      ai_feedback: string
      needs_review: boolean
      check_results?: Array<{
        criterion_score: number
        criterion: string
        earned: boolean
        missing?: string
      }>
      found_value?: string
      quality_feedback?: string[]
      reviewer_comment?: string
      final_score?: number
    }>
  }
  issue_tags: Array<{ tag: string; hit_count: number; total_count?: number; item_nos?: number[]; suggestion?: string }>
  issue_tags_summary: string
}

export interface ConfirmRequest {
  action: 'approve' | 'modify'
  modifications: Array<{
    item_id: string
    new_score?: number
    comment?: string
  }>
}

export interface ConfirmResponse {
  submission_id: string
  status: string
  final_score: number
  full_score: number
  score_rate: number
  issue_tags: Array<{ tag: string; hit_count: number; total_count?: number; item_nos?: number[]; suggestion?: string }>
  issue_tags_summary: string
}

export interface MySubmissionItem {
  submission_id: string
  calc_book_id: string
  calc_title: string
  status: string
  submitted_at: string
}

export interface CalcBookItem {
  book_code: string
  title: string
  description: string | null
  item_count: number
  total_score: number
}

export interface CreateBookPayload {
  bookCode: string
  title: string
  scorePerItem: number
  file: File
}

export const calcApi = {
  listBooks: () =>
    client.get<{ total: number; items: CalcBookItem[] }>('/calc/books'),

  createBook: (payload: CreateBookPayload) => {
    const form = new FormData()
    form.append('book_code', payload.bookCode)
    form.append('title', payload.title)
    form.append('score_per_item', String(payload.scorePerItem))
    form.append('file', payload.file)
    return client.post<{
      book_code: string
      title: string
      item_count: number
      total_score: number
    }>('/calc/books', form, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
  },

  listMySubmissions: () =>
    client.get<{ items: MySubmissionItem[] }>('/calc/my-submissions'),

  submit: (bookCode: string, file: File) => {
    const form = new FormData()
    form.append('book_code', bookCode)
    form.append('file', file)
    return client.post<CalcSubmitResponse>('/calc/submit', form, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
  },

  getPendingReviews: () =>
    client.get<{ items: PendingReviewItem[]; total: number }>('/calc/pending-reviews'),

  getSubmissionReview: (submissionId: string) =>
    client.get<ReviewDetail>(`/calc/my-submissions/${submissionId}`),

  getSubmissionReviewer: (submissionId: string) =>
    client.get<ReviewDetail>(`/calc/submissions/${submissionId}/review`),

  confirmReview: (submissionId: string, data: ConfirmRequest) =>
    client.post<ConfirmResponse>(`/calc/submissions/${submissionId}/confirm`, data),
}
