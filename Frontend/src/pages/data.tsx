import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, dataApi } from '@/lib/api'
import { useOrg } from '@/lib/auth'
import { useOrgTimezone } from '@/lib/dates'
import { useLang, type Lang } from '@/lib/i18n'
import type { Dataset, EventRow, ImportJob } from '@/lib/types'
import {
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
  fmtDate,
  useWebsites,
} from '@/components/common'
import { Alert, Label } from '@/components/ui/misc'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'

const STRINGS: Record<Lang, Record<string, string>> = {
  vi: {
    title: 'Quản lý dữ liệu',
    desc: 'Cổng nhập mọi nhật ký sự kiện: hành trình mua và vòng đời đơn sau mua (xác nhận, đóng gói, giao hàng, hoàn tiền, hỗ trợ).',
    sampleBtn: 'Tải mẫu CSV vòng đời đơn',
    sampleHint: 'Cột: mã sự kiện, mã đơn/case, hoạt động, thời gian, URL trang, người thực hiện, vai trò và giá trị đơn (revenue, chỉ điền ở Order Completed). Tên cột và hoạt động tiếng Việt được nhận diện tự động.',
    uploadTitle: 'Nhập CSV mới',
    website: 'Website',
    file: 'Tệp CSV',
    importName: 'Tên đợt nhập (không bắt buộc)',
    importNamePh: 'VD: Đơn hàng tháng 12',
    uploadBtn: 'Tải lên & phát hiện cột',
    uploading: 'Đang tải lên…',
    dropHint: 'Kéo thả file CSV vào đây, hoặc bấm để chọn tệp.',
    dropActive: 'Thả file để chọn.',
    notCsv: 'Chỉ chấp nhận tệp CSV (.csv).',
    detectedColumns: 'Cột phát hiện được',
    suggestedMapping: 'Ánh xạ gợi ý',
    mappingTitle: 'Ánh xạ cột',
    mappingHint: 'Chọn trường chuẩn cho mỗi cột nguồn. Để trống nếu muốn bỏ qua cột.',
    ignore: '— Bỏ qua cột —',
    previewBtn: 'Xem trước chất lượng',
    previewing: 'Đang xem trước…',
    qualityTitle: 'Báo cáo chất lượng dữ liệu',
    totalRows: 'Tổng số dòng',
    validRows: 'Dòng hợp lệ',
    invalidRows: 'Dòng lỗi',
    duplicateRows: 'Dòng trùng lặp',
    errorBreakdown: 'Lỗi theo loại',
    errorsTitle: 'Lỗi theo dòng',
    row: 'Dòng',
    code: 'Mã lỗi',
    field: 'Trường',
    message: 'Thông điệp',
    confirmBtn: 'Xác nhận nhập',
    confirming: 'Đang xác nhận…',
    confirmOk: 'Đã nhập xong. Dataset đã được tạo.',
    noFile: 'Chọn một tệp CSV trước.',
    noWebsite: 'Chọn website trước.',
    datasetsTitle: 'Datasets',
    noDatasets: 'Chưa có dataset nào. Nhập một tệp CSV để tạo dataset đầu tiên.',
    events: 'sự kiện',
    delete: 'Xóa',
    deleteConfirm: 'Xóa dataset này cùng toàn bộ sự kiện của nó?',
    deleteError: 'Không thể xóa dataset.',
    eventsTitle: 'Sự kiện trong dataset',
    activityFilter: 'Lọc theo hoạt động',
    activityFilterPh: 'VD: Product Viewed',
    noEvents: 'Dataset này chưa có sự kiện nào.',
    prev: 'Trước',
    next: 'Sau',
    pageOf: 'Trang',
    eventId: 'Event ID',
    caseId: 'Case ID',
    activity: 'Hoạt động',
    timestamp: 'Thời gian',
    pageUrl: 'URL trang',
    resource: 'Người thực hiện',
    createdAt: 'Ngày tạo',
    status: 'Trạng thái',
    sourceFile: 'Tệp nguồn',
  },
  en: {
    title: 'Data Management',
    desc: 'The import gateway for every event log: purchase journey and post-purchase order lifecycle (confirmation, packing, delivery, refunds, support).',
    sampleBtn: 'Download order-lifecycle CSV template',
    sampleHint: 'Columns: event id, order/case id, activity, timestamp, page URL, resource, resource role and order value (revenue, filled only on Order Completed). Vietnamese column and activity names are detected automatically.',
    uploadTitle: 'Import a new CSV',
    website: 'Website',
    file: 'CSV file',
    importName: 'Import name (optional)',
    importNamePh: 'E.g. December orders',
    uploadBtn: 'Upload & detect columns',
    uploading: 'Uploading…',
    dropHint: 'Drag & drop your CSV file here, or click to browse.',
    dropActive: 'Drop the file to select it.',
    notCsv: 'Only CSV files (.csv) are accepted.',
    detectedColumns: 'Detected columns',
    suggestedMapping: 'Suggested mapping',
    mappingTitle: 'Column mapping',
    mappingHint: 'Pick the canonical field for each source column. Leave blank to ignore a column.',
    ignore: '— Ignore column —',
    previewBtn: 'Preview quality',
    previewing: 'Previewing…',
    qualityTitle: 'Data quality report',
    totalRows: 'Total rows',
    validRows: 'Valid rows',
    invalidRows: 'Invalid rows',
    duplicateRows: 'Duplicate rows',
    errorBreakdown: 'Errors by type',
    errorsTitle: 'Per-row errors',
    row: 'Row',
    code: 'Code',
    field: 'Field',
    message: 'Message',
    confirmBtn: 'Confirm import',
    confirming: 'Confirming…',
    confirmOk: 'Import complete. The dataset has been created.',
    noFile: 'Choose a CSV file first.',
    noWebsite: 'Choose a website first.',
    datasetsTitle: 'Datasets',
    noDatasets: 'No datasets yet. Import a CSV file to create the first one.',
    events: 'events',
    delete: 'Delete',
    deleteConfirm: 'Delete this dataset and all of its events?',
    deleteError: 'Could not delete the dataset.',
    eventsTitle: 'Events in dataset',
    activityFilter: 'Filter by activity',
    activityFilterPh: 'E.g. Product Viewed',
    noEvents: 'This dataset has no events yet.',
    prev: 'Previous',
    next: 'Next',
    pageOf: 'Page',
    eventId: 'Event ID',
    caseId: 'Case ID',
    activity: 'Activity',
    timestamp: 'Timestamp',
    pageUrl: 'Page URL',
    resource: 'Resource',
    createdAt: 'Created',
    status: 'Status',
    sourceFile: 'Source file',
  },
}

const CANONICAL_FIELDS = [
  'event_id',
  'case_id',
  'activity',
  'timestamp',
  'page_url',
  'resource',
  'resource_role',
  'attributes',
]

type QualityReport = {
  total_rows?: number
  valid_rows?: number
  invalid_rows?: number
  duplicate_rows?: number
  error_breakdown?: Record<string, number>
  failure_reason?: string | null
}

type LooseImportJob = ImportJob & {
  source_filename?: string
  detected_columns?: string[]
  mapping?: Record<string, string> | null
}

type PreviewError = {
  row_number: number
  event_id?: string | null
  code: string
  field?: string | null
  message: string
}

type LooseDataset = Dataset & { total_events?: number; source_filename?: string }

function asRecord(v: unknown): Record<string, unknown> {
  return typeof v === 'object' && v !== null ? (v as Record<string, unknown>) : {}
}

function asQuality(v: unknown): QualityReport {
  const r = asRecord(v)
  const out: QualityReport = {}
  for (const k of ['total_rows', 'valid_rows', 'invalid_rows', 'duplicate_rows'] as const) {
    if (typeof r[k] === 'number') out[k] = r[k]
  }
  if (typeof r.failure_reason === 'string') out.failure_reason = r.failure_reason
  if (typeof r.error_breakdown === 'object' && r.error_breakdown !== null) {
    const eb: Record<string, number> = {}
    for (const [k, val] of Object.entries(r.error_breakdown as Record<string, unknown>)) {
      if (typeof val === 'number') eb[k] = val
    }
    out.error_breakdown = eb
  }
  return out
}

const FIELD_LABELS: Record<Lang, Record<string, string>> = {
  vi: {
    event_id: 'Mã sự kiện', case_id: 'Mã đơn / case', activity: 'Hoạt động',
    timestamp: 'Thời gian', page_url: 'URL trang', resource: 'Người thực hiện',
    resource_role: 'Vai trò / bộ phận', attributes: 'Thuộc tính bổ sung',
  },
  en: {
    event_id: 'Event ID', case_id: 'Order / case ID', activity: 'Activity',
    timestamp: 'Timestamp', page_url: 'Page URL', resource: 'Resource',
    resource_role: 'Role / department', attributes: 'Extra attributes',
  },
}

function downloadSampleCsv() {
  // Canonical columns (case_id / resource_role, not the order_id /
  // role aliases). revenue is an extra attribute read from the
  // Order Completed row only, so it stays blank on every other row.
  // Three short cases: a clean order, a failed payment retried, and
  // a delivered order that ends in support + refund.
  const rows = [
    'event_id,case_id,activity,timestamp,page_url,resource,resource_role,revenue',
    'mau-001-01,DH001,Product Viewed,2026-11-02T10:00:00+07:00,https://shop.example.com/product,,,',
    'mau-001-02,DH001,Added to Cart,2026-11-02T10:02:00+07:00,https://shop.example.com/cart,,,',
    'mau-001-03,DH001,Checkout Started,2026-11-02T10:05:00+07:00,https://shop.example.com/checkout,,,',
    'mau-001-04,DH001,Payment Initiated,2026-11-02T10:07:00+07:00,https://shop.example.com/payment,,,',
    'mau-001-05,DH001,Order Completed,2026-11-02T10:10:00+07:00,https://shop.example.com/order,,,499000',
    'mau-001-06,DH001,Order Confirmed,2026-11-02T11:00:00+07:00,,Nguyễn Văn An,Bán hàng,',
    'mau-001-07,DH001,Order Packed,2026-11-02T15:00:00+07:00,,Trần Thị Bình,Kho,',
    'mau-001-08,DH001,Order Shipped,2026-11-03T08:00:00+07:00,,Trần Thị Bình,Kho,',
    'mau-001-09,DH001,Order Delivered,2026-11-04T10:00:00+07:00,,Lê Văn Cường,Giao hàng,',
    'mau-002-01,DH002,Product Viewed,2026-11-02T13:00:00+07:00,https://shop.example.com/product,,,',
    'mau-002-02,DH002,Added to Cart,2026-11-02T13:03:00+07:00,https://shop.example.com/cart,,,',
    'mau-002-03,DH002,Checkout Started,2026-11-02T13:06:00+07:00,https://shop.example.com/checkout,,,',
    'mau-002-04,DH002,Payment Initiated,2026-11-02T13:08:00+07:00,https://shop.example.com/payment,,,',
    'mau-002-05,DH002,Payment Failed,2026-11-02T13:09:00+07:00,https://shop.example.com/payment,,,',
    'mau-002-06,DH002,Payment Initiated,2026-11-02T13:12:00+07:00,https://shop.example.com/payment,,,',
    'mau-002-07,DH002,Order Completed,2026-11-02T13:14:00+07:00,https://shop.example.com/order,,,349000',
    'mau-002-08,DH002,Order Confirmed,2026-11-02T14:00:00+07:00,,Nguyễn Văn An,Bán hàng,',
    'mau-002-09,DH002,Order Packed,2026-11-02T16:30:00+07:00,,Trần Thị Bình,Kho,',
    'mau-002-10,DH002,Order Shipped,2026-11-03T09:00:00+07:00,,Trần Thị Bình,Kho,',
    'mau-002-11,DH002,Order Delivered,2026-11-04T11:30:00+07:00,,Lê Văn Cường,Giao hàng,',
    'mau-003-01,DH003,Product Viewed,2026-11-02T15:00:00+07:00,https://shop.example.com/product,,,',
    'mau-003-02,DH003,Added to Cart,2026-11-02T15:04:00+07:00,https://shop.example.com/cart,,,',
    'mau-003-03,DH003,Checkout Started,2026-11-02T15:07:00+07:00,https://shop.example.com/checkout,,,',
    'mau-003-04,DH003,Payment Initiated,2026-11-02T15:09:00+07:00,https://shop.example.com/payment,,,',
    'mau-003-05,DH003,Order Completed,2026-11-02T15:11:00+07:00,https://shop.example.com/order,,,259000',
    'mau-003-06,DH003,Order Confirmed,2026-11-02T16:00:00+07:00,,Nguyễn Văn An,Bán hàng,',
    'mau-003-07,DH003,Order Packed,2026-11-03T08:30:00+07:00,,Trần Thị Bình,Kho,',
    'mau-003-08,DH003,Order Shipped,2026-11-03T14:00:00+07:00,,Trần Thị Bình,Kho,',
    'mau-003-09,DH003,Order Delivered,2026-11-05T09:00:00+07:00,,Lê Văn Cường,Giao hàng,',
    'mau-003-10,DH003,Support Requested,2026-11-05T15:00:00+07:00,,Phạm Thị Dung,Chăm sóc khách hàng,',
    'mau-003-11,DH003,Refund Completed,2026-11-06T10:00:00+07:00,,Hoàng Văn Em,Kế toán,',
  ]
  // UTF-8 BOM + CRLF so Excel on Windows shows Vietnamese correctly.
  const csv = '\uFEFF' + rows.join('\r\n') + '\r\n'
  const url = URL.createObjectURL(
    new Blob([csv], { type: 'text/csv;charset=utf-8' }),
  )
  const a = document.createElement('a')
  a.href = url
  a.download = 'trustcheckout-order-lifecycle-template.csv'
  a.click()
  URL.revokeObjectURL(url)
}

export function DataPage() {
  const { t, lang } = useLang()
  const s = STRINGS[lang]
  const { org, orgsLoading } = useOrg()
  const timeZone = useOrgTimezone()
  const qc = useQueryClient()
  const { data: websites } = useWebsites()

  const [websiteId, setWebsiteId] = useState<string>('')
  const [file, setFile] = useState<File | null>(null)
  const [importName, setImportName] = useState('')
  const [uploadError, setUploadError] = useState<string | null>(null)
  const [isDragging, setIsDragging] = useState(false)

  const [job, setJob] = useState<LooseImportJob | null>(null)
  const [columns, setColumns] = useState<string[]>([])
  const [mapping, setMapping] = useState<Record<string, string>>({})
  const [preview, setPreview] = useState<{ quality: QualityReport; errors: PreviewError[] } | null>(null)
  const [previewError, setPreviewError] = useState<string | null>(null)
  const [confirmError, setConfirmError] = useState<string | null>(null)
  const [confirmOk, setConfirmOk] = useState<string | null>(null)

  const [openDatasetId, setOpenDatasetId] = useState<string | null>(null)
  const [eventsPage, setEventsPage] = useState(1)
  const [activityFilter, setActivityFilter] = useState('')
  const [deleteError, setDeleteError] = useState<string | null>(null)

  const { data: datasetsData, isLoading, error, refetch } = useQuery({
    queryKey: ['datasets', org?.id],
    queryFn: () => dataApi.listDatasets(org!.id),
    enabled: !!org,
  })

  const eventsParams = useMemo(() => {
    const p: Record<string, string> = {
      page: String(eventsPage),
      page_size: '20',
    }
    if (activityFilter.trim()) p.activity = activityFilter.trim()
    return p
  }, [eventsPage, activityFilter])

  const { data: eventsData, isLoading: eventsLoading } = useQuery({
    queryKey: ['dataset-events', org?.id, openDatasetId, eventsParams],
    queryFn: () => dataApi.listEvents(org!.id, openDatasetId!, eventsParams),
    enabled: !!org && !!openDatasetId,
  })

  const uploadMut = useMutation({
    mutationFn: () => dataApi.uploadImport(org!.id, websiteId, file!, importName.trim() || undefined),
    onSuccess: (res) => {
      setUploadError(null)
      setPreview(null)
      setConfirmError(null)
      setConfirmOk(null)
      const r = asRecord(res)
      const importJob = asRecord(r.import_job) as unknown as LooseImportJob
      setJob(importJob)
      const cols = Array.isArray(r.columns) ? (r.columns as string[]) : (importJob.detected_columns ?? [])
      setColumns(cols)
      const suggested = asRecord(r.suggested_mapping)
      const next: Record<string, string> = {}
      for (const [k, v] of Object.entries(suggested)) {
        if (typeof v === 'string') next[k] = v
      }
      // Fall back to a mapping stored on the job, if any.
      if (Object.keys(next).length === 0 && importJob.mapping) {
        for (const [k, v] of Object.entries(importJob.mapping)) next[k] = v
      }
      setMapping(next)
      void qc.invalidateQueries({ queryKey: ['datasets', org!.id] })
    },
    onError: (e) => setUploadError(e instanceof Error ? e.message : t.error),
  })

  const previewMut = useMutation({
    mutationFn: () => dataApi.previewImport(org!.id, job!.id, mapping),
    onSuccess: (res) => {
      setPreviewError(null)
      const r = asRecord(res)
      const errs = Array.isArray(r.errors) ? (r.errors as PreviewError[]) : []
      setPreview({ quality: asQuality(r.quality_report), errors: errs })
    },
    onError: (e) => setPreviewError(e instanceof Error ? e.message : t.error),
  })

  const confirmMut = useMutation({
    mutationFn: async () => {
      // NOTE: dataApi.confirmImport posts with no body, but the backend
      // requires a JSON body (ConfirmImportRequest, all fields optional —
      // FastAPI 422 otherwise), so this goes through the shared axios
      // instance with an empty object body.
      const res = await api.post<Record<string, unknown>>(
        `/organizations/${org!.id}/imports/${job!.id}/confirm`,
        {},
      )
      return res.data
    },
    onSuccess: (res) => {
      setConfirmError(null)
      const ds = asRecord(asRecord(res).dataset)
      setConfirmOk(
        `${s.confirmOk} ${typeof ds.name === 'string' ? `(${ds.name})` : ''}`,
      )
      setJob(null)
      setColumns([])
      setMapping({})
      setPreview(null)
      void qc.invalidateQueries({ queryKey: ['datasets', org!.id] })
    },
    onError: (e) => setConfirmError(e instanceof Error ? e.message : t.error),
  })

  const deleteMut = useMutation({
    mutationFn: (datasetId: string) => dataApi.deleteDataset(org!.id, datasetId),
    onSuccess: (_r, datasetId) => {
      setDeleteError(null)
      if (openDatasetId === datasetId) setOpenDatasetId(null)
      void qc.invalidateQueries({ queryKey: ['datasets', org!.id] })
    },
    onError: (e) => setDeleteError(e instanceof Error ? e.message : t.error),
  })

  if (orgsLoading || isLoading) return <LoadingState />
  if (!org) {
    return (
      <>
        <PageHeader title={s.title} />
        <EmptyState message={t.noOrganization} />
      </>
    )
  }
  if (error || !datasetsData) {
    return (
      <ErrorState
        message={error instanceof Error ? error.message : t.error}
        onRetry={() => void refetch()}
      />
    )
  }

  const datasets = (datasetsData?.items ?? []) as LooseDataset[]
  const openDataset = datasets.find((d) => d.id === openDatasetId)
  const events: EventRow[] = eventsData?.items ?? []

  function handleUpload() {
    if (!file) {
      setUploadError(s.noFile)
      return
    }
    if (!websiteId) {
      setUploadError(s.noWebsite)
      return
    }
    uploadMut.mutate()
  }

  // Shared by the click-to-browse input and the drop zone: the
  // dropped file goes through exactly the same state as a picked
  // file, so the upload / mapping / preview flow is identical.
  // The picker already hints ".csv" via accept — the same rule
  // (extension check) is enforced here for dropped files.
  function selectFile(next: File | null) {
    if (next && !next.name.toLowerCase().endsWith('.csv')) {
      setUploadError(s.notCsv)
      return
    }
    setUploadError(null)
    setFile(next)
  }

  return (
    <>
      <PageHeader title={s.title} description={s.desc} />

      <Card className="mb-6">
        <CardHeader>
          <CardTitle>{s.uploadTitle}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-4 md:grid-cols-3">
            <div className="space-y-1.5">
              <Label htmlFor="data-website">{s.website}</Label>
              <Select value={websiteId} onValueChange={setWebsiteId}>
                <SelectTrigger id="data-website">
                  <SelectValue placeholder={s.website} />
                </SelectTrigger>
                <SelectContent>
                  {(websites ?? []).map((w) => (
                    <SelectItem key={w.id} value={w.id}>
                      {w.name} — {w.url}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="data-name">{s.importName}</Label>
              <Input
                id="data-name"
                value={importName}
                onChange={(e) => setImportName(e.target.value)}
                placeholder={s.importNamePh}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="data-file">{s.file}</Label>
              <div
                onDragOver={(e) => {
                  e.preventDefault()
                  e.dataTransfer.dropEffect = 'copy'
                  setIsDragging(true)
                }}
                onDragLeave={(e) => {
                  // Dragging over a child fires dragleave too — only
                  // clear the highlight when the pointer really
                  // leaves the zone.
                  if (!e.currentTarget.contains(e.relatedTarget as Node | null)) {
                    setIsDragging(false)
                  }
                }}
                onDrop={(e) => {
                  e.preventDefault()
                  setIsDragging(false)
                  const dropped = e.dataTransfer.files?.[0]
                  if (dropped) selectFile(dropped)
                }}
                className={`rounded-md border-2 border-dashed p-3 transition-colors ${
                  isDragging ? 'border-primary bg-primary/5' : ''
                }`}
              >
                <Input
                  id="data-file"
                  type="file"
                  accept=".csv,text/csv"
                  onChange={(e) => selectFile(e.target.files?.[0] ?? null)}
                />
                <p className="mt-2 text-xs text-muted-foreground">
                  {isDragging ? s.dropActive : s.dropHint}
                </p>
                {file ? (
                  <p className="mt-1 truncate font-mono text-xs" title={file.name}>
                    {file.name}
                  </p>
                ) : null}
              </div>
            </div>
          </div>
          {uploadError ? <Alert>{uploadError}</Alert> : null}
          <div className="flex flex-wrap items-center gap-3">
            <Button onClick={handleUpload} disabled={uploadMut.isPending}>
              {uploadMut.isPending ? s.uploading : s.uploadBtn}
            </Button>
            <Button variant="outline" onClick={downloadSampleCsv}>
              {s.sampleBtn}
            </Button>
          </div>
          <p className="text-xs text-muted-foreground">{s.sampleHint}</p>
          {confirmOk ? <Alert tone="success">{confirmOk}</Alert> : null}
        </CardContent>
      </Card>

      {job ? (
        <Card className="mb-6">
          <CardHeader>
            <CardTitle>
              {s.mappingTitle} — {job.name ?? job.source_filename ?? job.id.slice(0, 8)}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <p className="text-sm text-muted-foreground">
              {s.status}: {job.status}
              {job.source_filename ? ` · ${s.sourceFile}: ${job.source_filename}` : ''}
            </p>
            <p className="text-sm">
              {s.detectedColumns}: {columns.length > 0 ? columns.join(', ') : '—'}
            </p>
            <p className="text-sm text-muted-foreground">{s.mappingHint}</p>
            <div className="grid gap-3 md:grid-cols-2">
              {columns.map((col) => (
                <div key={col} className="flex items-center gap-2">
                  <span className="w-40 shrink-0 truncate font-mono text-xs">{col}</span>
                  <Select
                    value={mapping[col] ?? ''}
                    onValueChange={(v) =>
                      setMapping((m) => {
                        const next = { ...m }
                        if (v === '') delete next[col]
                        else next[col] = v
                        return next
                      })
                    }
                  >
                    <SelectTrigger>
                      <SelectValue placeholder={s.ignore} />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="">{s.ignore}</SelectItem>
                      {CANONICAL_FIELDS.map((f) => (
                        <SelectItem key={f} value={f}>
                          {FIELD_LABELS[lang][f] ?? f}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
              ))}
            </div>
            {previewError ? <Alert>{previewError}</Alert> : null}
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => previewMut.mutate()} disabled={previewMut.isPending}>
                {previewMut.isPending ? s.previewing : s.previewBtn}
              </Button>
              <Button
                onClick={() => confirmMut.mutate()}
                disabled={confirmMut.isPending || !preview}
                variant="secondary"
              >
                {confirmMut.isPending ? s.confirming : s.confirmBtn}
              </Button>
            </div>
            {confirmError ? <Alert>{confirmError}</Alert> : null}
            {preview ? (
              <div className="space-y-4 border-t pt-4">
                <h3 className="font-medium">{s.qualityTitle}</h3>
                <dl className="grid gap-2 text-sm sm:grid-cols-2 lg:grid-cols-4">
                  <QualityCell label={s.totalRows} value={preview.quality.total_rows} />
                  <QualityCell label={s.validRows} value={preview.quality.valid_rows} />
                  <QualityCell label={s.invalidRows} value={preview.quality.invalid_rows} />
                  <QualityCell label={s.duplicateRows} value={preview.quality.duplicate_rows} />
                </dl>
                {preview.quality.error_breakdown &&
                Object.keys(preview.quality.error_breakdown).length > 0 ? (
                  <div className="text-sm">
                    <p className="font-medium">{s.errorBreakdown}</p>
                    <ul className="mt-1 space-y-1 text-muted-foreground">
                      {Object.entries(preview.quality.error_breakdown).map(([k, v]) => (
                        <li key={k} className="flex justify-between gap-2">
                          <span>{k}</span>
                          <span className="font-medium text-foreground">{v}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                ) : null}
                {preview.errors.length > 0 ? (
                  <div>
                    <h4 className="mb-2 font-medium">
                      {s.errorsTitle} ({preview.errors.length})
                    </h4>
                    <div className="max-h-64 overflow-auto">
                      <Table>
                        <TableHeader>
                          <TableRow>
                            <TableHead>{s.row}</TableHead>
                            <TableHead>{s.code}</TableHead>
                            <TableHead>{s.field}</TableHead>
                            <TableHead>{s.message}</TableHead>
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          {preview.errors.map((e, i) => (
                            <TableRow key={`${e.row_number}-${i}`}>
                              <TableCell>{e.row_number}</TableCell>
                              <TableCell className="font-mono text-xs">{e.code}</TableCell>
                              <TableCell>{e.field ?? '—'}</TableCell>
                              <TableCell>{e.message}</TableCell>
                            </TableRow>
                          ))}
                        </TableBody>
                      </Table>
                    </div>
                  </div>
                ) : null}
              </div>
            ) : null}
          </CardContent>
        </Card>
      ) : null}

      {deleteError ? <Alert className="mb-4">{deleteError}</Alert> : null}

      <Card className="mb-6">
        <CardHeader>
          <CardTitle>
            {s.datasetsTitle} ({datasetsData?.total ?? datasets.length})
          </CardTitle>
        </CardHeader>
        <CardContent>
          {datasets.length === 0 ? (
            <EmptyState message={s.noDatasets} />
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>{s.importName}</TableHead>
                    <TableHead>{s.website}</TableHead>
                    <TableHead>{s.events}</TableHead>
                    <TableHead>{s.createdAt}</TableHead>
                    <TableHead>{t.actions}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {datasets.map((d) => {
                    const count = d.total_events
                    const site = websites?.find((w) => w.id === d.website_id)
                    return (
                      <TableRow key={d.id}>
                        <TableCell className="font-medium">
                          {d.name ?? d.source_filename ?? d.id.slice(0, 8)}
                        </TableCell>
                        <TableCell>{site?.name ?? d.website_id.slice(0, 8)}</TableCell>
                        <TableCell>{count}</TableCell>
                        <TableCell>{fmtDate(d.created_at, timeZone)}</TableCell>
                        <TableCell>
                          <div className="flex gap-2">
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={() => {
                                setOpenDatasetId(d.id)
                                setEventsPage(1)
                                setActivityFilter('')
                              }}
                            >
                              {t.viewDetails}
                            </Button>
                            <Button
                              size="sm"
                              variant="destructive"
                              disabled={deleteMut.isPending}
                              onClick={() => {
                                if (window.confirm(s.deleteConfirm)) deleteMut.mutate(d.id)
                              }}
                            >
                              {s.delete}
                            </Button>
                          </div>
                        </TableCell>
                      </TableRow>
                    )
                  })}
                </TableBody>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>

      {openDataset ? (
        <Card>
          <CardHeader>
            <CardTitle>
              {s.eventsTitle} — {openDataset.name ?? openDataset.source_filename ?? openDataset.id.slice(0, 8)}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="flex flex-wrap items-center gap-2">
              <Label htmlFor="data-activity">{s.activityFilter}</Label>
              <Input
                id="data-activity"
                className="w-64"
                value={activityFilter}
                onChange={(e) => {
                  setActivityFilter(e.target.value)
                  setEventsPage(1)
                }}
                placeholder={s.activityFilterPh}
              />
              <Button variant="outline" onClick={() => setOpenDatasetId(null)}>
                {t.back}
              </Button>
            </div>
            {eventsLoading ? (
              <p className="text-sm text-muted-foreground">{t.loading}</p>
            ) : events.length === 0 ? (
              <EmptyState message={s.noEvents} />
            ) : (
              <>
                <div className="overflow-x-auto">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>{s.eventId}</TableHead>
                        <TableHead>{s.caseId}</TableHead>
                        <TableHead>{s.activity}</TableHead>
                        <TableHead>{s.timestamp}</TableHead>
                        <TableHead>{s.pageUrl}</TableHead>
                        <TableHead>{s.resource}</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {events.map((e) => (
                        <TableRow key={e.event_id}>
                          <TableCell className="font-mono text-xs">{e.event_id}</TableCell>
                          <TableCell className="font-mono text-xs">{e.case_id}</TableCell>
                          <TableCell>{e.activity}</TableCell>
                          <TableCell>{fmtDate(e.timestamp, timeZone)}</TableCell>
                          <TableCell className="max-w-xs truncate text-xs">{e.page_url ?? '—'}</TableCell>
                          <TableCell className="max-w-xs truncate text-xs">{e.resource ?? '—'}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
                <div className="flex items-center gap-3 text-sm">
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={eventsPage <= 1}
                    onClick={() => setEventsPage((p) => Math.max(1, p - 1))}
                  >
                    {s.prev}
                  </Button>
                  <span>
                    {s.pageOf} {eventsData?.page ?? eventsPage} / {eventsData?.pages ?? 1} (
                    {eventsData?.total ?? events.length})
                  </span>
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={!eventsData || eventsPage >= eventsData.pages}
                    onClick={() => setEventsPage((p) => p + 1)}
                  >
                    {s.next}
                  </Button>
                </div>
              </>
            )}
          </CardContent>
        </Card>
      ) : null}
    </>
  )
}

function QualityCell({ label, value }: { label: string; value?: number }) {
  return (
    <div className="flex items-center justify-between gap-2 rounded-md border px-3 py-2">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="font-medium">{typeof value === 'number' ? String(value) : '—'}</dd>
    </div>
  )
}
