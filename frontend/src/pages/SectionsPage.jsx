import { logError, logInfo } from '../utils/logger'
import { useState, useEffect, useRef, useCallback, useMemo } from 'react'
import PageHeader from '../components/PageHeader'
import ActionButton from '../components/ActionButton'
import { Search, Plus, Loader2, X, Users, BookOpen, Layers, LayoutGrid, Printer, Edit, Trash2, AlertCircle, Check, FileSpreadsheet, Upload } from 'lucide-react'
import { useReactToPrint } from 'react-to-print'
import * as XLSX from 'xlsx'
import { academicAPI, studentsAPI, bulkSectionAPI } from '../services/api'
import SectionPicker from '../components/SectionPicker'
import { useAuth } from '../context/AuthContext'
import { useCampus } from '../context/CampusContext'
import { startGlobalLoading, stopGlobalLoading, updateGlobalLoading } from '../context/LoadingContext'
import StudentSectionReport from '../components/StudentSectionReport'
import { isElectron, printNode } from '../utils/printDocument'

// Above this many rows the import takes long enough that the app should show
// its loading screen instead of looking frozen.
const BIG_IMPORT_ROWS = 500

// A year level can be written in several forms: a section carries "1st
// Year", a student carries "1st Year Tesda Accredited" (or, from an older
// import, "1st Year Bundled"). They are the same year level, so they are
// normalised before the sections are grouped - otherwise the bundled
// sections ended up under "Other".
export const normaliseGrade = (raw) => {
  const value = String(raw || '').trim()
  if (!value) return ''
  const match = value.match(/(\d+)/)
  if (!match) return value
  const n = match[1]
  if (/college/i.test(value)) {
    if (n === '1') return 'College 1st Year'
    if (n === '2') return 'College 2nd Year'
    if (n === '3') return 'College 3rd Year'
    if (n === '4') return 'College 4th Year'
    return value
  }
  if (/year/i.test(value)) {
    if (n === '1') return '1st Year'
    if (n === '2') return '2nd Year'
    if (n === '3') return '3rd Year'
    if (n === '4') return '4th Year'
    return value
  }
  if (n === '11') return 'Grade 11'
  if (n === '12') return 'Grade 12'
  return value
}

export default function SectionsPage() {
  const { user } = useAuth()
  const isSuperuser = !!user?.isSuperuser
  const [students, setStudents] = useState([])
  const [sectionsList, setSectionsList] = useState([])
  const [loading, setLoading] = useState(true)
  const [search, setSearch] = useState('')
  const [toast, setToast] = useState(null)
  const reportRef = useRef()

  // Superadmin-only section deletion (two-step confirm inside the dialog).
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [deleteSaving, setDeleteSaving] = useState(false)

  // Import students by strand & section from Excel.
  const [showImport, setShowImport] = useState(false)
  const [importFile, setImportFile] = useState(null)
  const [importLoading, setImportLoading] = useState(false)
  const [importResult, setImportResult] = useState(null)
  const [importRowCount, setImportRowCount] = useState(0)
  const importInputRef = useRef(null)
  // Two-step import: parse -> editable confirmation -> commit.
  const [importStep, setImportStep] = useState('upload')
  const [importPreviewData, setImportPreviewData] = useState(null)
  const [activeSheet, setActiveSheet] = useState('')
  const [editedRecords, setEditedRecords] = useState([])
  const [sheetDefaults, setSheetDefaults] = useState({})
  // The import campus is explicit — the backend never falls back to a default.
  const { campuses: importCampuses } = useCampus()
  const [importCampusId, setImportCampusId] = useState('')
  useEffect(() => {
    if (importCampuses.length === 1) setImportCampusId(String(importCampuses[0].id))
  }, [importCampuses])

  const [showAdd, setShowAdd] = useState(false)
  const [addForm, setAddForm] = useState({ name: '', grade_level: '', track: '' })
  const [saving, setSaving] = useState(false)

  const [sectionViewDialog, setSectionViewDialog] = useState(false)
  const [selectedSectionData, setSelectedSectionData] = useState(null)

  const [sectionEditDialog, setSectionEditDialog] = useState(false)
  const [editStudent, setEditStudent] = useState(null)
  const [editForm, setEditForm] = useState({ section: '', track_strand: '', shs_grade: '', college_year: '' })
  const [editSaving, setEditSaving] = useState(false)

  const [printDialog, setPrintDialog] = useState(false)
  const [printStudents, setPrintStudents] = useState([])
  const [printFilters, setPrintFilters] = useState({})
  // 'full' = the full class list, 'simple' = names only (no LRN, gender,
  // contact number or strand).
  const [printVariant, setPrintVariant] = useState('full')

  const SECTION_PRINT_STYLE = `
    @page { size: A4 landscape; margin: 10mm; }
    html, body { background: #fff !important; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
    .print-report { box-shadow: none !important; border: none !important; margin: 0 !important; padding: 0 !important; width: 100% !important; }
    .print-report thead { display: table-header-group; }
    .print-report tr { page-break-inside: avoid; }
  `

  const reactToPrintFn = useReactToPrint({
    contentRef: reportRef,
    documentTitle: 'Student Section Report',
    pageStyle: SECTION_PRINT_STYLE,
  })

  // Electron routes through the main-process print pipeline (explicit A4
  // landscape) because the native dialog otherwise starts from the printer
  // driver's defaults.
  const handlePrint = useCallback(async () => {
    if (isElectron()) {
      try {
        await printNode(reportRef.current, {
          pageSize: 'A4',
          landscape: true,
          title: 'Student Section Report',
          extraCss: SECTION_PRINT_STYLE,
        })
      } catch (e) {
        showToast(e.message || 'Print failed', 'error')
      }
      return
    }
    reactToPrintFn()
  }, [reactToPrintFn])

  const showToast = (message, type = 'success') => {
    setToast({ message, type })
    setTimeout(() => setToast(null), 3500)
  }

  useEffect(() => {
    fetchData()
  }, [])

  const fetchData = async () => {
    try {
      setLoading(true)
      const [studentsData, sectionsData] = await Promise.all([
        studentsAPI.getAll(),
        academicAPI.getSections().catch(() => []),
      ])
      setStudents(studentsData.results || studentsData || [])
      setSectionsList(Array.isArray(sectionsData) ? sectionsData : sectionsData.results || [])
    } catch (err) {
      logError('Error fetching students:', err)
    } finally {
      setLoading(false)
    }
  }

  const groupedSections = useMemo(() => {
    // Sections shown from the Section table; students are grouped into them by name.
    const groups = sectionsList.map(sec => ({
      id: sec.id,
      section: sec.name,
      track_strand: sec.strand_name || sec.course_name || '',
      level_type: sec.level_type || '',
      grade: sec.grade_year || '',
      // The section's class adviser (School Config adviser manager) — the
      // class list print shows it on that section's sheet.
      adviser: sec.adviser || null,
      adviser_name: sec.adviser_name || '',
      students: [],
      source: 'table',
    }))

    const byName = new Map(groups.map(g => [String(g.section).trim().toLowerCase(), g]))
    const unassignedStudents = []

    // Graduated students leave the working roster: they are kept on the
    // Students page under the Graduated tab, but no longer sit in a section
    // roster or count toward its size.
    const isGraduated = (s) =>
      s.status === 'Graduated' || s.enrollment_status === 'Graduated' || (s.current_grade_level || '') === 'Graduated'

    students.forEach(s => {
      if (isGraduated(s)) return
      if (!s.section) {
        unassignedStudents.push(s)
        return
      }
      const key = String(s.section).trim().toLowerCase()
      const trackStrandInfo = s.strand_name || s.track_strand || s.strand || ''
      let g = byName.get(key)
      if (!g) {
        // Student belongs to a section not in the Section table — surface it as a card
        g = {
          id: `derived-${s.section}-${trackStrandInfo}`,
          section: s.section,
          track_strand: trackStrandInfo,
          level_type: s.level_type || '',
          grade: s.current_grade_level || s.grade || '',
          students: [],
          source: 'derived',
        }
        groups.push(g)
        byName.set(key, g)
      }
      if (!g.grade && (s.current_grade_level || s.grade)) {
        g.grade = normaliseGrade(s.current_grade_level || s.grade)
      }
      g.students.push(s)
    })

    // A section's table row can carry a stale grade_year; when every enrolled
    // student agrees on a different grade, trust the students — that is what
    // put a "Grade 12" card under the Grade 11 heading.
    groups.forEach(g => {
      if (g.students.length) {
        const grades = [...new Set(g.students.map(s => normaliseGrade(s.current_grade_level || s.grade)).filter(Boolean))]
        if (grades.length === 1) g.grade = grades[0]
      }
    })

    const sorted = groups.sort((a, b) => (a.section || '').toLowerCase().localeCompare((b.section || '').toLowerCase()))

    if (unassignedStudents.length > 0) {
      sorted.push({
        section: 'Unassigned',
        track_strand: '',
        level_type: '',
        grade: '',
        students: unassignedStudents,
        isUnassigned: true,
      })
    }

    return sorted
  }, [students, sectionsList])

  const filteredSections = useMemo(() => {
    if (!search) return groupedSections
    const q = search.toLowerCase()
    return groupedSections.filter(s =>
      s.section?.toLowerCase().includes(q) ||
      s.track_strand?.toLowerCase().includes(q) ||
      s.grade?.toLowerCase().includes(q)
    )
  }, [search, groupedSections])

  const totalStudents = students.length
  const totalSections = groupedSections.filter(s => !s.isUnassigned).length
  const shsCount = students.filter(s => s.level_type === 'SHS').length
  const bunCount = students.filter(s => s.level_type === 'BUN' || s.level_type === 'COL').length

  const statCards = [
    { label: 'Total Students', value: totalStudents, icon: Users, statBg: 'bg-blue-50', iconBg: 'bg-blue-100', iconColor: 'text-blue-600' },
    { label: 'Total Sections', value: totalSections, icon: LayoutGrid, statBg: 'bg-green-50', iconBg: 'bg-green-100', iconColor: 'text-green-600' },
    { label: 'SHS Students', value: shsCount, icon: BookOpen, statBg: 'bg-amber-50', iconBg: 'bg-amber-100', iconColor: 'text-amber-600' },
    { label: 'Bundled/College', value: bunCount, icon: Layers, statBg: 'bg-purple-50', iconBg: 'bg-purple-100', iconColor: 'text-purple-600' },
  ]

  const handleCloseModal = () => {
    setShowAdd(false)
    setAddForm({ name: '', grade_level: '', track: '' })
  }

  // Grade level drives which offering list the Track field shows: SHS grades
  // pick a strand; the bundled years pick a course.
  const isShsGrade = addForm.grade_level === 'Grade 11' || addForm.grade_level === 'Grade 12'
  const [strandOptions, setStrandOptions] = useState([])
  const [courseOptions, setCourseOptions] = useState([])
  useEffect(() => {
    if (!showAdd) return
    if (isShsGrade) {
      academicAPI.getStrandsByLevel('SHS').then(d => setStrandOptions(Array.isArray(d) ? d : d?.results || [])).catch(() => setStrandOptions([]))
    } else if (addForm.grade_level) {
      academicAPI.getCoursesByLevel('BUN').then(d => setCourseOptions(Array.isArray(d) ? d : d?.results || [])).catch(() => setCourseOptions([]))
    }
  }, [showAdd, isShsGrade, addForm.grade_level])

  const handleSave = async () => {
    if (saving) return
    if (!addForm.name.trim()) { showToast('Section name is required', 'error'); return }
    setSaving(true)
    try {
      // Backend Section model: name, level_type (SHS/BUN), grade_year,
      // strand (SHS) or course (Bundled).
      const gradeMap = {
        'Grade 11': { level_type: 'SHS', grade_year: 'Grade 11' },
        'Grade 12': { level_type: 'SHS', grade_year: 'Grade 12' },
        '1st Year Bundled': { level_type: 'BUN', grade_year: '1st Year' },
        '2nd Year Bundled': { level_type: 'BUN', grade_year: '2nd Year' },
      }
      const payload = { name: addForm.name.trim(), ...(gradeMap[addForm.grade_level] || {}), is_active: true }
      if (isShsGrade && addForm.track) payload.strand = Number(addForm.track)
      if (!isShsGrade && addForm.track) payload.course = Number(addForm.track)
      await academicAPI.createSection(payload)
      handleCloseModal()
      showToast('Section created successfully')
      await fetchData()
    } catch (err) {
      showToast(err?.response?.data?.detail || err?.response?.data?.name?.[0] || 'Failed to add section', 'error')
    } finally {
      setSaving(false)
    }
  }

  const handleOpenSectionView = (sectionData) => {
    setSelectedSectionData(sectionData)
    setConfirmDelete(false)
    setSectionViewDialog(true)
  }

  // A bundled class teaches a course, an SHS class a strand - so the
  // column in the class list is named after what it really holds.
  const classListIsCourse = ['BUN', 'COL'].includes(
    String(selectedSectionData?.level_type || '').toUpperCase(),
  )

  const handleDeleteSection = async () => {
    if (deleteSaving || !selectedSectionData) return
    setDeleteSaving(true)
    try {
      await academicAPI.deleteSection(selectedSectionData.id)
      setSectionViewDialog(false)
      setSelectedSectionData(null)
      setConfirmDelete(false)
      showToast('Section deleted')
      await fetchData()
    } catch (err) {
      const msg = err?.response?.status === 403
        ? 'Only administrators can delete sections'
        : err?.response?.data?.detail || 'Failed to delete section'
      showToast(msg, 'error')
    } finally {
      setDeleteSaving(false)
    }
  }

  const handleOpenEditSection = (student) => {
    setEditStudent(student)
    setEditForm({
      section: student.section || '',
      track_strand: student.track_strand || student.strand || '',
      shs_grade: student.shs_grade || '',
      college_year: student.college_year || '',
    })
    setSectionEditDialog(true)
  }

  // ---------------------------------------------------------------------------
  // Bulk assign section (by track + grade + level type)
  // ---------------------------------------------------------------------------
  const [showBulk, setShowBulk] = useState(false)
  const [bulkForm, setBulkForm] = useState({ level_type: 'SHS', grade_level: '', track: '', strand: '', section: '' })
  const [bulkOptions, setBulkOptions] = useState({ tracks: [], strands: [], sections: [] })
  const [bulkPreview, setBulkPreview] = useState(null)
  const [bulkSelected, setBulkSelected] = useState({})
  const [bulkIncludeDropouts, setBulkIncludeDropouts] = useState(false)
  const [bulkLoading, setBulkLoading] = useState(false)
  const [bulkSaving, setBulkSaving] = useState(false)
  const [bulkError, setBulkError] = useState(null)

  const GRADE_OPTIONS = {
    SHS: ['Grade 11', 'Grade 12'],
    BUN: ['1st Year Tesda Accredited', '2nd Year Tesda Accredited'],
    COL: ['College 1st Year', 'College 2nd Year'],
  }

  const openBulkAssign = async () => {
    setShowBulk(true)
    setBulkPreview(null)
    setBulkSelected({})
    setBulkError(null)
    setBulkForm({ level_type: 'SHS', grade_level: '', track: '', strand: '', section: '' })
    try {
      const [sections, tracks, strands] = await Promise.all([
        academicAPI.getSections().catch(() => []),
        academicAPI.getTracks().catch(() => []),
        academicAPI.getStrands().catch(() => []),
      ])
      setBulkOptions({
        sections: (Array.isArray(sections) ? sections : sections.results || []),
        tracks: (Array.isArray(tracks) ? tracks : tracks.results || []),
        strands: (Array.isArray(strands) ? strands : strands.results || []),
      })
    } catch {
      setBulkError('Failed to load sections, tracks and strands')
    }
  }

  // Strands belonging to the selected track (matched by track CODE, since the
  // Track dropdown works in codes). StrandSerializer exposes track_code.
  const bulkStrandsForTrack = useMemo(() => {
    if (!bulkForm.track) return []
    return (bulkOptions.strands || []).filter(
      s => String(s.track_code || '') === String(bulkForm.track)
    )
  }, [bulkForm.track, bulkOptions.strands])

  // The target sections for the chosen year level - a class belongs to one
  // year level, so only those are offered.
  const bulkSectionsForGrade = useMemo(() => {
    const list = bulkOptions.sections || []
    if (!bulkForm.grade_level) return list
    return list.filter(s => !s.grade_year || s.grade_year === bulkForm.grade_level)
  }, [bulkOptions.sections, bulkForm.grade_level])


  const handleBulkPreview = async () => {
    if (!bulkForm.grade_level || !bulkForm.track || !bulkForm.section) {
      setBulkError('Choose a grade level, track and target section first')
      return
    }
    setBulkLoading(true)
    setBulkError(null)
    try {
      const res = await bulkSectionAPI.preview({ ...bulkForm, include_dropouts: bulkIncludeDropouts })
      setBulkPreview(res)
      const sel = {}
      ;[...(res.moving || []), ...(res.staying || [])].forEach(s => { sel[s.id] = true })
      setBulkSelected(sel)
    } catch (err) {
      setBulkError(err?.response?.data?.error || 'Failed to build preview')
    } finally {
      setBulkLoading(false)
    }
  }

  const handleBulkApply = async () => {
    const ids = Object.entries(bulkSelected).filter(([, v]) => v).map(([k]) => Number(k))
    if (!ids.length) { setBulkError('Select at least one student'); return }
    setBulkSaving(true)
    setBulkError(null)
    try {
      const res = await bulkSectionAPI.apply({
        ...bulkForm,
        include_dropouts: bulkIncludeDropouts,
        student_ids: ids,
      })
      showToast(`Assigned ${res.updated} student(s) to ${res.section}`)
      setShowBulk(false)
      fetchData()
    } catch (err) {
      setBulkError(err?.response?.data?.error || 'Failed to assign section')
    } finally {
      setBulkSaving(false)
    }
  }

  const handleSaveSectionEdit = async () => {
    if (!editStudent || editSaving) return
    setEditSaving(true)
    try {
      await studentsAPI.patch(editStudent.id, editForm)
      // The section decides the strand and the year level, so mirror that
      // locally instead of keeping the values the form was opened with.
      const sec = sectionsList.find(s => s.name === editForm.section)
      const applied = {
        ...editForm,
        track_strand: sec?.strand_name || sec?.course_name || editForm.track_strand,
      }
      if (sec?.grade_year) {
        const m = String(sec.grade_year).match(/(\d+)/)
        if (m) {
          if (/year/i.test(sec.grade_year)) {
            applied.college_year = m[1]
            applied.shs_grade = ''
          } else {
            applied.shs_grade = m[1]
            applied.college_year = ''
          }
        }
      }
      const updated = students.map(s => s.id === editStudent.id ? { ...s, ...applied } : s)
      setStudents(updated)
      if (selectedSectionData) {
        selectedSectionData.students = selectedSectionData.students.map(s =>
          s.id === editStudent.id ? { ...s, ...applied } : s
        )
      }
      setSectionEditDialog(false)
      setEditStudent(null)
      showToast('Section updated')
    } catch (err) {
      showToast('Failed to update section', 'error')
    } finally {
      setEditSaving(false)
    }
  }

  const handlePrintSection = (sectionData, variant = 'full') => {
    const sorted = [...sectionData.students].sort((a, b) =>
      (a.last_name || '').localeCompare(b.last_name || '')
    )
    setPrintVariant(variant)
    setPrintStudents(sorted)
    setPrintFilters({
      section: sectionData.isUnassigned ? 'Unassigned' : sectionData.section,
      gradeLevel: sectionData.grade,
      strand: sectionData.track_strand,
      levelType: sectionData.level_type,
      adviser: sectionData.adviser_name || '',
    })
    setPrintDialog(true)
  }

  // ---- Excel import (students by strand & section) -----------------------
  // Column layout the importer expects. The sheet's first column is
  // "Student Name" in "Last, First Middle" form; the second Address and
  // Contact Number columns belong to the guardian. Tuition columns are
  // optional.
  const IMPORT_COLUMNS = [
    'Student Name', 'First Name', 'Middle Name', 'Last Name', 'Address', 'Gender',
    'Strand', 'LRN Number', 'DOB', 'Contact Number', 'Guardian/Parent', 'Address',
    'Contact Number', 'Section', 'Grade Level', 'School Year', 'Tuition', 'Amount Paid',
  ]

  const downloadImportTemplate = () => {
    const rows = [
      IMPORT_COLUMNS,
      ['Dela Cruz, Juan Pedro', 'Juan', 'Pedro', 'Dela Cruz', 'Poblacion, Sagay City', 'Male',
        'Bartending (NCII)', '136512345678', '01/15/2007', '09171234567', 'Maria Dela Cruz',
        'Poblacion, Sagay City', '09181234567', 'BTG-11A', 'Grade 11', '2026-2027', '12000', '3000'],
      ['Santos, Maria Cruz', 'Maria', 'Cruz', 'Santos', 'Brgy Old Sagay', 'Female',
        'House Keeping', '136512345679', '03/09/2008', '09171234568', 'Liza Santos',
        'Brgy Old Sagay', '09181234568', 'HK-11A', 'Grade 11', '2026-2027', '11000', '0'],
    ]
    const ws = XLSX.utils.aoa_to_sheet(rows)
    const wb = XLSX.utils.book_new()
    XLSX.utils.book_append_sheet(wb, ws, 'Student Data Enrollment')
    XLSX.writeFile(wb, 'student_import_template.xlsx')
  }

  // Step 1: parse the file and let the operator inspect what was understood.
  // Nothing is written until handleImportCommit runs.
  const handlePreviewFile = async (campusOverride) => {
    if (!importFile) return
    const chosenCampus = campusOverride || importCampusId ||
      (importCampuses.length === 1 ? String(importCampuses[0].id) : '')
    if (!chosenCampus) {
      showToast('Choose the campus to import into', 'error')
      return
    }
    if (importFile.size > 10 * 1024 * 1024) {
      showToast('File size exceeds the 10MB limit', 'error')
      return
    }
    setImportCampusId(String(chosenCampus))
    setImportLoading(true)
    setImportResult(null)
    try {
      const formData = new FormData()
      formData.append('file', importFile)
      formData.append('campus', String(chosenCampus))
      const preview = await studentsAPI.importPreview(formData)
      if (!preview?.success) {
        setImportResult({ success: false, error: preview?.error || 'Could not read the file' })
        showToast('Could not read the file', 'error')
        return
      }
      setImportPreviewData(preview)
      setEditedRecords(preview.records || [])
      const defaults = {}
      ;(preview.sheets || []).forEach(s => { defaults[s.sheet] = { ...(s.defaults || {}) } })
      setSheetDefaults(defaults)
      const first = (preview.sheets || []).find(s => !s.skipped_reason)
      setActiveSheet(first?.sheet || '')
      setImportStep('review')
      showToast(`${preview.totals?.records || 0} students ready to review`, 'success')
    } catch (err) {
      setImportResult({ success: false, error: err?.response?.data?.error || 'Could not read the file' })
      showToast('Could not read the file', 'error')
    } finally {
      setImportLoading(false)
    }
  }

  // Step 2: commit exactly the rows the operator reviewed and edited.
  const handleImportCommit = async () => {
    if (!editedRecords.length) return
    setImportLoading(true)
    setImportResult(null)
    const big = editedRecords.length > BIG_IMPORT_ROWS
    if (big) startGlobalLoading(`Importing ${editedRecords.length} students — please wait`)
    const progressId = typeof crypto !== 'undefined' && crypto.randomUUID
      ? crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(36).slice(2)}`
    let pollTimer = null
    const stopPolling = () => { if (pollTimer) { clearInterval(pollTimer); pollTimer = null } }
    try {
      const payload = {
        progress_id: progressId,
        campus: importCampusId,
        records: editedRecords.map(r => ({ sheet: r.sheet, row: r.row, values: r.values })),
      }
      if (big) {
        pollTimer = setInterval(async () => {
          try {
            const p = await studentsAPI.importProgress(progressId)
            if (!p || !p.total) return
            updateGlobalLoading(`Importing ${p.total} students — ${p.done} of ${p.total} done`)
            if (p.finished) stopPolling()
          } catch { stopPolling() }
        }, 1500)
      }
      const res = await studentsAPI.importCommit(payload)
      setImportResult(res)
      showToast(res?.message || 'Import finished', res?.success ? 'success' : 'error')
      if (res?.success) {
        await fetchData()
        setImportFile(null)
        setImportRowCount(0)
        setImportPreviewData(null)
        setEditedRecords([])
        setImportStep('upload')
        if (importInputRef.current) importInputRef.current.value = ''
      }
    } catch (err) {
      setImportResult({ success: false, error: err?.response?.data?.error || 'Import failed' })
      showToast('Import failed', 'error')
    } finally {
      stopPolling()
      setImportLoading(false)
      if (big) stopGlobalLoading()
    }
  }

  const updateRecord = (index, field, value) => {
    setEditedRecords(prev => prev.map((r, i) => i === index
      ? {
          ...r,
          values: { ...r.values, [field]: value },
          // A corrected cell no longer needs its old warning.
          issues: (r.issues || []).filter(issue => issue.field !== field),
        }
      : r))
  }

  const applySheetDefault = (sheet, field, value) => {
    setSheetDefaults(prev => ({ ...prev, [sheet]: { ...(prev[sheet] || {}), [field]: value } }))
    setEditedRecords(prev => prev.map(r => r.sheet === sheet
      ? {
          ...r,
          values: { ...r.values, [field]: value },
          issues: (r.issues || []).filter(issue => issue.field !== field),
        }
      : r))
  }

  const handleExportExcel = (sectionData) => {
    const sorted = [...sectionData.students].sort((a, b) =>
      (a.last_name || '').localeCompare(b.last_name || '')
    )
    const gradeYear = (s) => {
      if (s.level_type === 'SHS') return s.shs_grade ? `Grade ${s.shs_grade}` : 'SHS'
      if (s.level_type === 'BUN' || s.level_type === 'COL') {
        const ym = { '1': '1st Year', '2': '2nd Year' }
        return ym[s.college_year] || s.year_level || ''
      }
      return s.current_grade_level || s.grade || ''
    }
    // Bundled/College sections print the Course instead of Track/Strand
    const isCourseLevel = sorted.length > 0 && sorted.every(s => s.level_type === 'BUN' || s.level_type === 'COL')
    const trackHeader = isCourseLevel ? 'Course' : 'Track/Strand'
    const trackValue = (s) => isCourseLevel
      ? (s.course || s.course_name || s.track_strand || s.strand_name || '')
      : (s.strand_name || s.track_strand || '')
    const rows = sorted.map((s, i) => ({
      'No.': i + 1,
      'LRN': s.lrn || '',
      'Full Name': `${s.last_name || ''}, ${s.first_name || ''} ${s.middle_name ? s.middle_name.charAt(0) + '.' : ''}`.trim(),
      'Gender': s.gender || '',
      'Grade/Year': gradeYear(s),
      [trackHeader]: trackValue(s),
      'Section': s.section || sectionData.section || '',
    }))
    const ws = XLSX.utils.json_to_sheet(rows)
    ws['!cols'] = [{ wch: 5 }, { wch: 14 }, { wch: 32 }, { wch: 8 }, { wch: 12 }, { wch: 22 }, { wch: 16 }]
    const wb = XLSX.utils.book_new()
    XLSX.utils.book_append_sheet(wb, ws, (String(sectionData.section).slice(0, 28) || 'Section'))
    XLSX.writeFile(wb, `${String(sectionData.section || 'section').replace(/[\\/:*?"<>|]/g, '_')}_students_${new Date().toISOString().split('T')[0]}.xlsx`)
    showToast('Section list exported to Excel')
  }

  const levelTypeColor = (type) => {
    if (type === 'SHS') return { bg: 'bg-green-100', text: 'text-green-700' }
    if (type === 'BUN') return { bg: 'bg-amber-100', text: 'text-amber-700' }
    if (type === 'COL') return { bg: 'bg-red-100', text: 'text-red-700' }
    return { bg: 'bg-gray-100', text: 'text-gray-600' }
  }

  return (
    <div>
      <PageHeader
        title="Student Sections"
        subtitle="View and print student lists by section"
        breadcrumbs={[{ label: 'Dashboard', href: '/' }, { label: 'Academic' }, { label: 'Sections' }]}
        actions={
          <>
            <ActionButton icon={Upload} size="sm" onClick={() => { setShowImport(true); setImportResult(null) }}>Import Students</ActionButton>
            <ActionButton icon={Users} size="sm" onClick={openBulkAssign}>Bulk Assign Section</ActionButton>
            <ActionButton icon={Plus} size="sm" onClick={() => setShowAdd(true)}>Add Section</ActionButton>
          </>
        }
      />

      <div className="flex flex-row justify-between gap-4 mb-5">
        {statCards.map((stat, i) => (
          <div key={i} className={`${stat.statBg} rounded-2xl p-4 flex-1 border border-transparent`}>
            <div className="flex items-center justify-between mb-3">
              <div className={`w-10 h-10 ${stat.iconBg} rounded-xl flex items-center justify-center`}>
                <stat.icon size={20} className={stat.iconColor} />
              </div>
            </div>
            <p className="text-xl sm:text-2xl font-bold text-gray-800">{stat.value}</p>
            <p className="text-xs sm:text-sm text-gray-500 mt-0.5">{stat.label}</p>
          </div>
        ))}
      </div>

      <div className="bg-white rounded-2xl border border-gray-100 p-4 mb-5">
        <div className="relative">
          <Search size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400" />
          <input type="text" placeholder="Search sections by name, track, or grade..." value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="w-full pl-9 pr-4 py-2.5 border border-gray-200 rounded-xl text-sm bg-gray-50 text-gray-900" />
        </div>
      </div>

      {showImport && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          <div className="absolute inset-0 bg-black/40 backdrop-blur-sm" onClick={() => !importLoading && setShowImport(false)} />
          <div className="relative bg-white rounded-2xl shadow-2xl z-10 w-full max-w-3xl max-h-[92vh] overflow-y-auto">
            <div className="sticky top-0 bg-white px-6 py-4 border-b border-gray-100 flex items-center justify-between rounded-t-2xl">
              <h2 className="text-lg font-semibold text-gray-900 flex items-center gap-2">
                <Upload size={18} className="text-blue-600" /> Import Students by Strand &amp; Section
              </h2>
              <button onClick={() => setShowImport(false)} disabled={importLoading}
                className="w-8 h-8 flex items-center justify-center rounded-lg hover:bg-gray-100 text-gray-400">
                <X size={18} />
              </button>
            </div>

            <div className="p-6 space-y-4">
              {importStep === 'upload' && (
              <>
              {/* layout example */}
              <div className="rounded-xl border border-gray-200 overflow-hidden">
                <div className="px-4 py-2.5 bg-gray-50 border-b border-gray-200 flex items-center justify-between">
                  <span className="text-xs font-semibold text-gray-600 uppercase tracking-wide">Expected file layout</span>
                  <button onClick={downloadImportTemplate}
                    className="text-xs font-medium text-blue-600 hover:text-blue-700 flex items-center gap-1">
                    <FileSpreadsheet size={13} /> Download template
                  </button>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-[11px]">
                    <thead className="bg-gray-50 text-gray-600">
                      <tr>
                        {IMPORT_COLUMNS.map((c, i) => (
                          <th key={`${c}-${i}`} className="px-2.5 py-1.5 border-b border-gray-200 whitespace-nowrap font-medium">{c}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      <tr className="text-gray-500">
                        <td className="px-2.5 py-1.5 border-b border-gray-100 whitespace-nowrap">Dela Cruz, Juan Pedro</td>
                        <td className="px-2.5 py-1.5 border-b border-gray-100">Juan</td>
                        <td className="px-2.5 py-1.5 border-b border-gray-100">Pedro</td>
                        <td className="px-2.5 py-1.5 border-b border-gray-100">Dela Cruz</td>
                        <td className="px-2.5 py-1.5 border-b border-gray-100">Student address</td>
                        <td className="px-2.5 py-1.5 border-b border-gray-100">Male</td>
                        <td className="px-2.5 py-1.5 border-b border-gray-100">Strand / course</td>
                        <td className="px-2.5 py-1.5 border-b border-gray-100">LRN</td>
                        <td className="px-2.5 py-1.5 border-b border-gray-100">01/15/2007</td>
                        <td className="px-2.5 py-1.5 border-b border-gray-100">Student contact</td>
                        <td className="px-2.5 py-1.5 border-b border-gray-100">Guardian name</td>
                        <td className="px-2.5 py-1.5 border-b border-gray-100">Guardian address</td>
                        <td className="px-2.5 py-1.5 border-b border-gray-100">Guardian contact</td>
                        <td className="px-2.5 py-1.5 border-b border-gray-100">Section</td>
                        <td className="px-2.5 py-1.5 border-b border-gray-100">Grade Level</td>
                        <td className="px-2.5 py-1.5 border-b border-gray-100">School Year</td>
                        <td className="px-2.5 py-1.5 border-b border-gray-100">Tuition</td>
                        <td className="px-2.5 py-1.5 border-b border-gray-100">Amount Paid</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
                <div className="px-4 py-2.5 bg-gray-50 border-t border-gray-100 text-[11px] text-gray-500 space-y-1">
                  <p><strong className="text-gray-700">Student Name</strong> is written as <em>Last, First Middle</em> (it fills the name when the name columns are empty).</p>
                  <p>The sheet has <strong className="text-gray-700">two</strong> Address and Contact Number columns — the first pair belongs to the student, the second to the guardian.</p>
                  <p><strong className="text-gray-700">Section</strong> + <strong className="text-gray-700">Grade Level</strong> create the section if it does not exist yet; students are matched by LRN and updated, never duplicated.</p>
                  <p>The file must be <strong className="text-gray-700">.xlsx</strong> (sheet name &ldquo;Student Data Enrollment&rdquo; or the active sheet).</p>
                  <p><strong className="text-gray-700">Tuition</strong>, <strong className="text-gray-700">Amount Paid</strong> and <strong className="text-gray-700">School Year</strong> are optional. With a Tuition column the student&rsquo;s fee for that year is set (and the balance becomes Tuition minus Amount Paid); with an Amount Paid column it is also written into that year&rsquo;s tuition ledger. Without them the fee is set later from the Enroll page or the cashier.</p>
                  <p>Large sheets are fine — 500 students import in about ten seconds. Every row is placed into the section named in its <strong className="text-gray-700">Section</strong> column, and the section is created if it does not exist yet.</p>
                </div>
              </div>

              {/* file picker */}
              <div className="flex flex-wrap items-center gap-3">
                <label className="text-xs font-medium text-gray-600">
                  Campus
                  <select value={importCampusId} onChange={e => setImportCampusId(e.target.value)}
                    className="ml-2 px-2 py-1.5 text-xs border border-gray-200 rounded-lg bg-white text-gray-900">
                    <option value="">Choose a campus…</option>
                    {importCampuses.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
                  </select>
                </label>
                <input ref={importInputRef} type="file" accept=".xlsx,.xls" onChange={(e) => { setImportFile(e.target.files?.[0] || null); setImportRowCount(0); setImportResult(null) }}
                  className="text-sm text-gray-600 file:mr-3 file:px-3 file:py-1.5 file:rounded-lg file:border-0 file:bg-blue-50 file:text-blue-700 file:text-sm file:font-medium hover:file:bg-blue-100" />
                <ActionButton onClick={() => handlePreviewFile()} disabled={!importFile || !importCampusId || importLoading} icon={importLoading ? Loader2 : Upload}>
                  {importLoading ? 'Reading…' : 'Preview & Review'}
                </ActionButton>
                {importFile && <span className="text-xs text-gray-500">{importFile.name}</span>}
              </div>
              </>
              )}

              {/* editable confirmation screen */}
              {importStep === 'review' && importPreviewData && (
                <div className="space-y-4">
                  <div className="rounded-xl bg-blue-50 border border-blue-200 p-3 text-xs text-blue-800 space-y-2">
                    <p>Review the {importPreviewData.totals?.records || 0} student(s) below. Fix a cell by typing in it;
                      rows with problems are highlighted. Nothing is saved until you confirm.</p>
                    <label className="flex items-center gap-2">
                      <span className="font-semibold">Importing into</span>
                      <select value={importCampusId}
                        onChange={e => { setImportCampusId(e.target.value); handlePreviewFile(e.target.value) }}
                        className="px-2 py-1 text-xs border border-blue-200 rounded-lg bg-white text-gray-900">
                        {importCampuses.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
                      </select>
                      <span className="text-[10px] text-blue-600">Changing campus re-checks every row.</span>
                    </label>
                  </div>

                  <div className="flex flex-wrap gap-2">
                    {(importPreviewData.sheets || []).map(s => (
                      <button key={s.sheet} onClick={() => setActiveSheet(s.sheet)}
                        className={`px-3 py-1.5 rounded-lg text-xs font-medium border ${activeSheet === s.sheet ? 'bg-blue-600 text-white border-blue-600' : 'bg-gray-50 text-gray-600 border-gray-200'}`}>
                        {s.sheet}
                        <span className="ml-1 opacity-70">({s.skipped_reason ? 'skipped' : (s.record_count ?? s.records?.length ?? 0)})</span>
                      </button>
                    ))}
                  </div>

                  {(importPreviewData.sheets || []).filter(s => s.sheet === activeSheet).map(s => (
                    <div key={s.sheet} className="space-y-3">
                      {s.skipped_reason ? (
                        <p className="text-xs text-amber-700 bg-amber-50 border border-amber-200 rounded-lg p-3">{s.skipped_reason}</p>
                      ) : (
                        <>
                          <p className="text-xs text-gray-500">
                            Header row {s.header_row || '?'} &middot; columns read:{' '}
                            {Object.entries(s.detected_columns || {}).filter(([, col]) => col).map(([field, col]) => `${field} → ${col}`).join(', ') || 'none'}
                          </p>
                          <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 rounded-xl border border-gray-200 p-3 bg-gray-50">
                            {['section', 'level_type', 'grade_level', 'strand', 'course'].map(field => (
                              <label key={field} className="text-[11px] text-gray-500">
                                {field.replace('_', ' ')}
                                <input
                                  list={field === 'section' ? 'import-sections' : undefined}
                                  value={(sheetDefaults[s.sheet] || {})[field] || ''}
                                  onChange={e => applySheetDefault(s.sheet, field, e.target.value)}
                                  className="mt-1 w-full px-2 py-1.5 text-xs border border-gray-200 rounded-lg bg-white text-gray-900" />
                              </label>
                            ))}
                            <datalist id="import-sections">
                              {sectionsList.map(sec => <option key={sec.id} value={sec.name} />)}
                            </datalist>
                          </div>
                        </>
                      )}
                    </div>
                  ))}

                  {editedRecords.some(r => r.sheet === activeSheet) && (
                    <div className="max-h-[46vh] overflow-auto rounded-xl border border-gray-200">
                      <table className="w-full text-[11px]">
                        <thead className="bg-gray-50 text-gray-600 sticky top-0">
                          <tr>
                            {['campus', 'lrn', 'last_name', 'first_name', 'middle_name', 'gender', 'grade_level', 'section', 'strand', 'address'].map(field => (
                              <th key={field} className="px-2 py-1.5 text-left whitespace-nowrap border-b border-gray-200">{field.replace('_', ' ')}</th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {editedRecords.map((r, idx) => r.sheet !== activeSheet ? null : (
                            <tr key={`${r.sheet}-${r.row}`} className={(r.issues || []).length ? 'bg-amber-50/60' : ''}>
                              {['campus', 'lrn', 'last_name', 'first_name', 'middle_name', 'gender', 'grade_level', 'section', 'strand', 'address'].map(field => (
                                <td key={field} className="px-1 py-1 border-b border-gray-100 align-top">
                                  <input value={r.values?.[field] || ''}
                                    onChange={e => updateRecord(idx, field, e.target.value)}
                                    className="w-full min-w-[70px] px-1.5 py-1 border border-gray-200 rounded bg-white text-gray-900" />
                                  {(r.issues || []).filter(i => i.field === field).map((issue, n) => (
                                    <span key={n} title={issue.message} className="block text-[9px] text-amber-700 mt-0.5">⚠ {issue.code}</span>
                                  ))}
                                </td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}

                  <div className="flex flex-wrap items-center gap-3">
                    <ActionButton variant="secondary" onClick={() => setImportStep('upload')} disabled={importLoading}>
                      Back
                    </ActionButton>
                    <ActionButton onClick={handleImportCommit} disabled={importLoading || !editedRecords.length} icon={importLoading ? Loader2 : Check}>
                      {importLoading ? 'Importing…' : `Confirm & Import ${editedRecords.length} students`}
                    </ActionButton>
                  </div>
                </div>
              )}

              {/* result */}
              {importResult && (
                <div className={`rounded-xl border p-4 text-sm space-y-2 ${importResult.success ? 'bg-emerald-50 border-emerald-200' : 'bg-red-50 border-red-200'}`}>
                  {importResult.success ? (
                    <>
                      <p className="font-semibold text-emerald-800">{importResult.message}</p>
                      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-center">
                        <div className="bg-white/70 rounded-lg p-2"><p className="text-[10px] text-gray-500 uppercase">Created</p><p className="text-lg font-bold text-gray-900">{importResult.created_count || 0}</p></div>
                        <div className="bg-white/70 rounded-lg p-2"><p className="text-[10px] text-gray-500 uppercase">Updated</p><p className="text-lg font-bold text-gray-900">{importResult.updated_count || 0}</p></div>
                        <div className="bg-white/70 rounded-lg p-2"><p className="text-[10px] text-gray-500 uppercase">Sections new</p><p className="text-lg font-bold text-gray-900">{importResult.sections_created || 0}</p></div>
                        <div className="bg-white/70 rounded-lg p-2"><p className="text-[10px] text-gray-500 uppercase">Rows</p><p className="text-lg font-bold text-gray-900">{importResult.total_rows_processed || 0}</p></div>
                      </div>
                      {/* The importer reports the columns it understood, so a
                          file whose headers are named differently can be
                          spotted instead of silently landing everyone under
                          "No Section". */}
                      {importResult.detected_columns && Object.keys(importResult.detected_columns).length > 0 && (
                        <details className="text-xs">
                          <summary className="cursor-pointer text-gray-500">Columns the importer read</summary>
                          <p className="mt-1 text-gray-600">
                            {Object.entries(importResult.detected_columns).map(([field, header]) => (
                              <span key={field} className="inline-block mr-2 mb-1">
                                <span className="text-gray-400">{field}:</span> {header}
                              </span>
                            ))}
                          </p>
                        </details>
                      )}
                      {(importResult.rows_without_section || []).length > 0 && (
                        <div className="rounded-lg bg-amber-50 border border-amber-200 p-2">
                          <p className="text-xs font-semibold text-amber-800">
                            {importResult.rows_with_section || 0} row(s) got a section; these did not (they will sit under &ldquo;No Section&rdquo;):
                          </p>
                          <ul className="list-disc pl-4 text-[11px] text-amber-700">
                            {(importResult.rows_without_section || []).map((r, i) => <li key={i}>{r}</li>)}
                          </ul>
                          <p className="text-[11px] text-amber-700 mt-1">
                            Check the sheet has a section column (any heading works) and upload it again, or use
                            Bulk Assign Section.
                          </p>
                        </div>
                      )}
                      {importResult.unmapped_strands && Object.keys(importResult.unmapped_strands).length > 0 && (
                        <div className="rounded-lg bg-blue-50 border border-blue-200 p-2">
                          <p className="text-xs font-semibold text-blue-800">
                            Strand names in the sheet that do not match a strand here:
                          </p>
                          <ul className="list-disc pl-4 text-[11px] text-blue-700">
                            {Object.entries(importResult.unmapped_strands).map(([name, count]) => (
                              <li key={name}>{name} &mdash; {count} student{count === 1 ? '' : 's'}</li>
                            ))}
                          </ul>
                          <p className="text-[11px] text-blue-700 mt-1">
                            Add these as alternate names on the matching strand (Django admin &rarr; Tracks &rarr;
                            Strands &rarr; Alternate names) and upload the file again - the students then link to
                            the right strand and section.
                          </p>
                        </div>
                      )}
                    </>
                  ) : (
                    <p className="font-semibold text-red-700">{importResult.error || 'Import failed'}</p>
                  )}
                  {(importResult.warnings || []).length > 0 && (
                    <div>
                      <p className="text-xs font-semibold text-amber-700">Warnings</p>
                      <ul className="list-disc pl-5 text-xs text-amber-800 space-y-0.5">
                        {importResult.warnings.map((w, i) => <li key={i}>{w}</li>)}
                      </ul>
                    </div>
                  )}
                  {(importResult.errors || []).length > 0 && (
                    <div>
                      <p className="text-xs font-semibold text-red-700">Errors</p>
                      <ul className="list-disc pl-5 text-xs text-red-700 space-y-0.5">
                        {importResult.errors.map((e, i) => <li key={i}>{e}</li>)}
                      </ul>
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {showAdd && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          <div className="absolute inset-0 bg-black/40 backdrop-blur-sm" onClick={handleCloseModal} />
          <div className="relative bg-white rounded-2xl shadow-2xl z-10 w-full max-w-md">
            <div className="sticky top-0 bg-white border-b border-gray-100 px-6 py-4 flex items-center justify-between rounded-t-2xl">
              <h2 className="text-lg font-semibold text-gray-900 flex items-center gap-2">
                <LayoutGrid size={18} className="text-blue-600" /> Add Section
              </h2>
              <button onClick={handleCloseModal} className="w-8 h-8 flex items-center justify-center rounded-lg hover:bg-gray-100 text-gray-400 hover:text-gray-600 transition-colors">
                <X size={18} />
              </button>
            </div>
            <div className="p-6 space-y-4">
              <div>
                <label className="block text-xs font-medium text-gray-500 mb-1">Section Name <span className="text-red-500">*</span></label>
                <input placeholder="e.g. STEM-A" value={addForm.name} onChange={e => setAddForm({ ...addForm, name: e.target.value })}
                  className="w-full px-3 py-2.5 border border-gray-200 rounded-xl text-sm bg-gray-50 text-gray-900" />
              </div>
              <div>
                <label className="block text-xs font-medium text-gray-500 mb-1">Grade Level <span className="text-red-500">*</span></label>
                <select value={addForm.grade_level} onChange={e => setAddForm({ ...addForm, grade_level: e.target.value })}
                  className="w-full px-3 py-2.5 border border-gray-200 rounded-xl text-sm bg-gray-50 text-gray-900">
                  <option value="">Select grade level</option>
                  <option value="Grade 11">Grade 11</option>
                  <option value="Grade 12">Grade 12</option>
                  <option value="1st Year Bundled">1st Year Bundled</option>
                  <option value="2nd Year Bundled">2nd Year Bundled</option>
                </select>
              </div>
              {addForm.grade_level && (
                <div>
                  <label className="block text-xs font-medium text-gray-500 mb-1">
                    {isShsGrade ? 'Strand' : 'Course'} <span className="text-red-500">*</span>
                  </label>
                  <select value={addForm.track} onChange={e => setAddForm({ ...addForm, track: e.target.value })}
                    className="w-full px-3 py-2.5 border border-gray-200 rounded-xl text-sm bg-gray-50 text-gray-900">
                    <option value="">{isShsGrade ? 'Select strand' : 'Select course'}</option>
                    {(isShsGrade ? strandOptions : courseOptions).map(o => (
                      <option key={o.id} value={o.id}>{o.name}</option>
                    ))}
                  </select>
                  {isShsGrade && !strandOptions.length && (
                    <p className="text-[11px] text-amber-600 mt-1">No active strands found — add them on the Tracks page first.</p>
                  )}
                  {!isShsGrade && !courseOptions.length && (
                    <p className="text-[11px] text-amber-600 mt-1">No active Bundled courses found — add them on the Tracks page first.</p>
                  )}
                </div>
              )}
            </div>
            <div className="px-6 py-4 border-t border-gray-100 flex justify-end gap-3">
              <ActionButton variant="secondary" onClick={handleCloseModal}>Cancel</ActionButton>
              <ActionButton onClick={handleSave}>Save</ActionButton>
            </div>
          </div>
        </div>
      )}

      {loading ? (
        <div className="flex items-center justify-center py-12">
          <Loader2 size={32} className="animate-spin text-blue-600" />
          <span className="ml-2 text-gray-500">Loading students...</span>
        </div>
      ) : filteredSections.length === 0 ? (
        <div className="text-center py-12 bg-white rounded-2xl border border-gray-100">
          <Users size={48} className="mx-auto text-gray-300 mb-3" />
          <p className="text-gray-500">No sections found</p>
        </div>
      ) : (
        (() => {
          // Sections grouped under their grade level, "No Section" last.
          const gradeOrder = ['Grade 11', 'Grade 12', '1st Year', '2nd Year', 'College 1st Year', 'College 2nd Year']
          const buckets = gradeOrder
            .map(g => ({ grade: g, items: filteredSections.filter(s => !s.isUnassigned && (s.grade || '') === g) }))
            .filter(b => b.items.length)
          const others = filteredSections.filter(s => !s.isUnassigned && !gradeOrder.includes(s.grade || ''))
          if (others.length) buckets.push({ grade: 'Other', items: others })
          const unassigned = filteredSections.filter(s => s.isUnassigned)
          if (unassigned.length) buckets.push({ grade: 'No Section', items: unassigned })

          return buckets.map(bucket => (
            <div key={bucket.grade} className="mb-7">
              <div className="flex items-center gap-2 mb-3">
                <h3 className="text-sm font-bold text-gray-700 uppercase tracking-wide">{bucket.grade}</h3>
                <span className="text-xs text-gray-400">{bucket.items.length} section{bucket.items.length !== 1 ? 's' : ''}</span>
                <div className="flex-1 h-px bg-gray-200" />
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                {bucket.items.map((section, idx) => (
                  <div key={String(section.id ?? idx)}
                    onClick={() => handleOpenSectionView(section)}
                    className={`rounded-2xl p-5 cursor-pointer transition-all border-2 hover:shadow-md hover:-translate-y-0.5 ${section.isUnassigned ? 'border-amber-300 bg-amber-50/30' : 'border-gray-100 bg-white hover:border-blue-200'}`}>
                    <div className="flex items-start justify-between mb-3">
                      <h3 className={`text-lg font-bold ${section.isUnassigned ? 'text-amber-700' : 'text-gray-900'}`}>
                        {section.section}
                      </h3>
                      {section.isUnassigned ? (
                        <span className="text-[11px] font-medium px-2.5 py-1 rounded-full bg-amber-100 text-amber-700">No Section</span>
                      ) : (
                        <span className={`text-[11px] font-medium px-2.5 py-1 rounded-full ${levelTypeColor(section.level_type).bg} ${levelTypeColor(section.level_type).text}`}>
                          {section.level_type || 'N/A'}
                        </span>
                      )}
                    </div>
                    {section.track_strand && !section.isUnassigned && (
                      <p className="text-sm text-gray-500 mb-2">{section.track_strand}</p>
                    )}
                    {section.isUnassigned && (
                      <p className="text-sm text-amber-600 mb-2">Students without assigned section</p>
                    )}
                    <div className={`flex items-center gap-2 p-3 rounded-xl ${section.isUnassigned ? 'bg-amber-100/50' : 'bg-gray-100'}`}>
                      <Users size={18} className={section.isUnassigned ? 'text-amber-500' : 'text-gray-500'} />
                      <span className="text-sm font-medium text-gray-700">{section.students.length} student{section.students.length !== 1 ? 's' : ''}</span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          ))
        })()
      )}

      {/* Section View Dialog */}
      {sectionViewDialog && selectedSectionData && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          <div className="absolute inset-0 bg-black/40 backdrop-blur-sm" onClick={() => { setSectionViewDialog(false); setSelectedSectionData(null); setConfirmDelete(false) }} />
          <div className="relative bg-white rounded-2xl shadow-2xl z-10 w-full max-w-4xl max-h-[90vh] flex flex-col">
            <div className="shrink-0 px-6 py-4 border-b border-gray-100 flex items-center justify-between">
              <div className="flex items-center gap-2">
                {isSuperuser && !selectedSectionData.isUnassigned && typeof selectedSectionData.id === 'number' && (
                  confirmDelete ? (
                    <div className="flex items-center gap-1.5 mr-1">
                      <span className="text-xs text-red-600 font-medium">Delete this section?</span>
                      <button onClick={handleDeleteSection} disabled={deleteSaving}
                        className="px-2.5 py-1.5 text-xs font-semibold text-white bg-red-600 hover:bg-red-700 rounded-lg disabled:opacity-50">
                        {deleteSaving ? 'Deleting…' : 'Yes, delete'}
                      </button>
                      <button onClick={() => setConfirmDelete(false)}
                        className="px-2.5 py-1.5 text-xs font-medium text-gray-600 hover:bg-gray-100 rounded-lg">Cancel</button>
                    </div>
                  ) : (
                    <button onClick={() => setConfirmDelete(true)}
                      className="px-2.5 py-1.5 text-xs font-medium text-red-600 hover:bg-red-50 border border-red-200 rounded-lg transition-colors mr-1">
                      Delete
                    </button>
                  )
                )}
                <LayoutGrid size={20} className="text-blue-600" />
                <h2 className="text-lg font-semibold text-gray-900">Section: {selectedSectionData.section}</h2>
                {selectedSectionData.track_strand && (
                  <span className="text-xs px-2 py-0.5 rounded-full bg-amber-100 text-amber-700">{selectedSectionData.track_strand}</span>
                )}
                <span className={`text-xs px-2 py-0.5 rounded-full ${levelTypeColor(selectedSectionData.level_type).bg} ${levelTypeColor(selectedSectionData.level_type).text}`}>
                  {selectedSectionData.level_type || 'N/A'}
                </span>
                <span className="text-xs px-2 py-0.5 rounded-full bg-blue-100 text-blue-700">{selectedSectionData.students.length} students</span>
              </div>
              <button onClick={() => { setSectionViewDialog(false); setSelectedSectionData(null); setConfirmDelete(false) }} className="p-1 hover:bg-gray-100 rounded-lg transition-colors">
                <X size={20} className="text-gray-400" />
              </button>
            </div>
            <div className="flex-1 overflow-auto p-6">
              <table className="w-full text-sm">
                <thead className="bg-gray-50 border-b text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                  <tr>
                    <th className="px-3 py-2.5 w-10">#</th>
                    <th className="px-3 py-2.5">Student Name</th>
                    <th className="px-3 py-2.5">LRN</th>
                    <th className="px-3 py-2.5">Grade Level</th>
                    <th className="px-3 py-2.5">{classListIsCourse ? 'Course' : 'Track/Strand'}</th>
                    <th className="px-3 py-2.5 w-16"></th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-50">
                  {[...selectedSectionData.students]
                    .sort((a, b) => (a.last_name || '').localeCompare(b.last_name || ''))
                    .map((student, idx) => (
                      <tr key={student.id} className="hover:bg-gray-50">
                        <td className="px-3 py-2.5 text-gray-500">{idx + 1}</td>
                        <td className="px-3 py-2.5 font-medium text-gray-800">
                          {student.last_name}, {student.first_name} {student.middle_name ? `${student.middle_name.charAt(0)}.` : ''}
                        </td>
                        <td className="px-3 py-2.5 text-gray-600">{student.lrn || '---'}</td>
                        <td className="px-3 py-2.5">
                          <span className="text-xs px-2 py-0.5 rounded-full bg-blue-50 text-blue-700">{student.current_grade_level || student.grade || '---'}</span>
                        </td>
                        <td className="px-3 py-2.5 text-gray-600">
                          {classListIsCourse
                            ? (student.course || student.course_name || student.track_strand || '---')
                            : (student.track_strand || student.strand || '---')}
                        </td>
                        <td className="px-3 py-2.5">
                          <button onClick={(e) => { e.stopPropagation(); handleOpenEditSection(student) }}
                            className="p-1.5 hover:bg-blue-50 rounded-lg text-blue-600 transition-colors" title="Edit section">
                            <Edit size={15} />
                          </button>
                        </td>
                      </tr>
                    ))}
                </tbody>
              </table>
            </div>
            <div className="shrink-0 px-6 py-4 border-t border-gray-100 flex justify-between items-center">
              <div className="flex gap-2">
                <button onClick={() => handleExportExcel(selectedSectionData)}
                  className="px-4 py-2.5 text-sm font-medium text-white bg-green-600 hover:bg-green-700 rounded-xl transition-colors flex items-center gap-2">
                  <FileSpreadsheet size={16} /> Export Excel
                </button>
                <button onClick={() => { setSectionViewDialog(false); handlePrintSection(selectedSectionData) }}
                  className="px-4 py-2.5 text-sm font-medium text-white bg-blue-600 hover:bg-blue-700 rounded-xl transition-colors flex items-center gap-2">
                  <Printer size={16} /> Print Section List
                </button>
                <button onClick={() => { setSectionViewDialog(false); handlePrintSection(selectedSectionData, 'simple') }}
                  title="Name list only - no LRN, gender, contact number or strand"
                  className="px-4 py-2.5 text-sm font-medium text-blue-700 bg-blue-50 hover:bg-blue-100 border border-blue-200 rounded-xl transition-colors flex items-center gap-2">
                  <Printer size={16} /> Print Simple List
                </button>
              </div>
              <button onClick={() => { setSectionViewDialog(false); setSelectedSectionData(null); setConfirmDelete(false) }}
                className="px-4 py-2.5 text-sm font-medium text-gray-700 bg-gray-100 hover:bg-gray-200 rounded-xl transition-colors">
                Close
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Edit Section Assignment Dialog */}
      {sectionEditDialog && editStudent && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          <div className="absolute inset-0 bg-black/40 backdrop-blur-sm" onClick={() => { setSectionEditDialog(false); setEditStudent(null) }} />
          <div className="relative bg-white rounded-2xl shadow-2xl z-10 w-full max-w-md">
            <div className="px-6 py-4 border-b border-gray-100 flex items-center justify-between">
              <h2 className="text-lg font-semibold text-gray-900 flex items-center gap-2">
                <Edit size={18} className="text-blue-600" /> Edit Section
              </h2>
              <button onClick={() => { setSectionEditDialog(false); setEditStudent(null) }} className="p-1 hover:bg-gray-100 rounded-lg transition-colors">
                <X size={18} className="text-gray-400" />
              </button>
            </div>
            <div className="p-6 space-y-4">
              <p className="text-sm text-gray-500">
                {editStudent.last_name}, {editStudent.first_name}
              </p>
              <div>
                <label className="block text-xs font-medium text-gray-500 mb-1">Section</label>
                <SectionPicker
                  sections={sectionsList}
                  value={editForm.section}
                  onChange={(name) => setEditForm({ ...editForm, section: name })}
                  placeholder="Select a section"
                />
                <p className="text-[11px] text-gray-400 mt-1">
                  The section carries the strand and year level - moving a student moves
                  them with it.
                </p>
              </div>
              <div>
                <label className="block text-xs font-medium text-gray-500 mb-1">Track/Strand</label>
                <input value={editForm.track_strand} onChange={e => setEditForm({ ...editForm, track_strand: e.target.value })}
                  disabled
                  className="w-full px-3 py-2.5 border border-gray-200 rounded-xl text-sm bg-gray-100 text-gray-500 cursor-not-allowed" />
                <p className="text-[11px] text-gray-400 mt-1">
                  Set by the section the student is in.
                </p>
              </div>
              <div>
                <label className="block text-xs font-medium text-gray-500 mb-1">SHS Grade</label>
                <select value={editForm.shs_grade} onChange={e => setEditForm({ ...editForm, shs_grade: e.target.value })}
                  className="w-full px-3 py-2.5 border border-gray-200 rounded-xl text-sm bg-gray-50 text-gray-900">
                  <option value="">None</option>
                  <option value="11">Grade 11</option>
                  <option value="12">Grade 12</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium text-gray-500 mb-1">College Year</label>
                <select value={editForm.college_year} onChange={e => setEditForm({ ...editForm, college_year: e.target.value })}
                  className="w-full px-3 py-2.5 border border-gray-200 rounded-xl text-sm bg-gray-50 text-gray-900">
                  <option value="">None</option>
                  <option value="1">1st Year</option>
                  <option value="2">2nd Year</option>
                </select>
              </div>
            </div>
            <div className="px-6 py-4 border-t border-gray-100 flex justify-end gap-3">
              <button onClick={() => { setSectionEditDialog(false); setEditStudent(null) }}
                className="px-4 py-2.5 text-sm font-medium text-gray-700 bg-gray-100 hover:bg-gray-200 rounded-xl transition-colors">Cancel</button>
              <button onClick={handleSaveSectionEdit} disabled={editSaving}
                className="px-4 py-2.5 text-sm font-medium text-white bg-blue-600 hover:bg-blue-700 rounded-xl transition-colors disabled:opacity-50 flex items-center gap-2">
                {editSaving ? <Loader2 size={16} className="animate-spin" /> : null} Save
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Print Dialog */}
      {printDialog && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          <div className="absolute inset-0 bg-black/40 backdrop-blur-sm" onClick={() => { setPrintDialog(false); setPrintStudents([]) }} />
          <div className="relative bg-white rounded-2xl shadow-2xl z-10 w-full max-w-4xl max-h-[90vh] flex flex-col">
            <div className="shrink-0 px-6 py-4 border-b border-gray-100 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Printer size={20} className="text-blue-600" />
                <h2 className="text-lg font-semibold text-gray-900">
                Print {printVariant === 'simple' ? 'Simple List' : 'Section'}: {printFilters.section}
              </h2>
                <span className="ml-2 px-2 py-0.5 bg-blue-50 text-blue-700 text-xs font-medium rounded-full">{printStudents.length} students</span>
              </div>
              <button onClick={() => { setPrintDialog(false); setPrintStudents([]) }} className="p-1 hover:bg-gray-100 rounded-lg transition-colors">
                <X size={20} className="text-gray-400" />
              </button>
            </div>
            <div className="flex-1 overflow-auto p-6">
              <div className="mb-4 p-3 bg-blue-50 rounded-xl text-sm text-blue-800">
                This report will include {printStudents.length} students.
                {printFilters.section && <> | Section: {printFilters.section}</>}
                {printFilters.gradeLevel && <> | Grade: {printFilters.gradeLevel}</>}
                {printFilters.strand && <> | Track: {printFilters.strand}</>}
                {printVariant === 'simple' && <> | Simple list - no LRN, gender, contact number or strand per row.</>}
              </div>
              <div className="border border-gray-200 rounded-xl overflow-auto">
                <StudentSectionReport
                  ref={reportRef}
                  students={printStudents}
                  filters={printFilters}
                  variant={printVariant}
                />
              </div>
            </div>
            <div className="shrink-0 px-6 py-4 border-t border-gray-100 flex justify-end gap-3">
              <button onClick={() => { setPrintDialog(false); setPrintStudents([]) }}
                className="px-4 py-2.5 text-sm font-medium text-gray-700 bg-gray-100 hover:bg-gray-200 rounded-xl transition-colors">Close</button>
              <button onClick={handlePrint} disabled={printStudents.length === 0}
                className="px-4 py-2.5 text-sm font-medium text-white bg-blue-600 hover:bg-blue-700 rounded-xl transition-colors disabled:opacity-50 flex items-center gap-2">
                <Printer size={16} /> Print
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Bulk Assign Section Dialog */}
      {showBulk && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          <div className="absolute inset-0 bg-gray-900/40 backdrop-blur-sm" onClick={() => setShowBulk(false)} />
          <div className="relative bg-white rounded-2xl shadow-2xl w-full max-w-4xl max-h-[90vh] overflow-y-auto">
            <div className="sticky top-0 z-10 flex items-center justify-between px-6 py-4 bg-white border-b border-gray-100 rounded-t-2xl">
              <div>
                <h3 className="font-semibold text-gray-900">Bulk Assign Section</h3>
                <p className="text-xs text-gray-500">Enrol a whole track into a section. Preview first - nothing saves until you confirm.</p>
              </div>
              <button onClick={() => setShowBulk(false)} className="w-8 h-8 flex items-center justify-center rounded-lg hover:bg-gray-100 text-gray-400 hover:text-gray-600">
                <X size={18} />
              </button>
            </div>

            <div className="p-6 space-y-4">
              {bulkError && (
                <div className="flex items-start gap-2 p-3 rounded-xl bg-red-50 border border-red-200">
                  <AlertCircle size={16} className="text-red-600 mt-0.5 shrink-0" />
                  <p className="text-sm text-red-700">{bulkError}</p>
                </div>
              )}

              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
                <div>
                  <label className="block text-xs font-medium text-gray-500 mb-1">Level Type</label>
                  <select value={bulkForm.level_type}
                    onChange={e => setBulkForm({ ...bulkForm, level_type: e.target.value, grade_level: '' })}
                    className="w-full px-3 py-2.5 border border-gray-200 rounded-xl text-sm bg-gray-50 text-gray-900">
                    <option value="SHS">SHS</option>
                    <option value="BUN">Bundled</option>
                    <option value="COL">College</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-gray-500 mb-1">Grade Level</label>
                  <select value={bulkForm.grade_level}
                    onChange={e => setBulkForm({ ...bulkForm, grade_level: e.target.value, section: '' })}
                    className="w-full px-3 py-2.5 border border-gray-200 rounded-xl text-sm bg-gray-50 text-gray-900">
                    <option value="">Select</option>
                    {(GRADE_OPTIONS[bulkForm.level_type] || []).map(g => <option key={g} value={g}>{g}</option>)}
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-gray-500 mb-1">Track</label>
                  <select value={bulkForm.track}
                    onChange={e => setBulkForm({ ...bulkForm, track: e.target.value, strand: '' })}
                    className="w-full px-3 py-2.5 border border-gray-200 rounded-xl text-sm bg-gray-50 text-gray-900">
                    <option value="">Select</option>
                    {bulkOptions.tracks.map(t => <option key={t.id} value={t.code}>{t.code}</option>)}
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-gray-500 mb-1">
                    Strand {bulkForm.track ? '' : <span className="text-gray-400">(pick a track first)</span>}
                  </label>
                  <select value={bulkForm.strand}
                    disabled={!bulkForm.track}
                    onChange={e => setBulkForm({ ...bulkForm, strand: e.target.value })}
                    className="w-full px-3 py-2.5 border border-gray-200 rounded-xl text-sm bg-gray-50 text-gray-900 disabled:opacity-50 disabled:cursor-not-allowed">
                    <option value="">All strands in track</option>
                    {bulkStrandsForTrack.map(s => <option key={s.id} value={s.code}>{s.code}</option>)}
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-gray-500 mb-1">Assign to Section</label>
                  <select value={bulkForm.section}
                    onChange={e => setBulkForm({ ...bulkForm, section: e.target.value })}
                    className="w-full px-3 py-2.5 border border-gray-200 rounded-xl text-sm bg-gray-50 text-gray-900">
                    <option value="">Select</option>
                    {bulkSectionsForGrade.map(s => (
                      <option key={s.id} value={s.name}>
                        {s.name}{s.grade_year ? ` (${s.grade_year})` : ''}{s.strand_name ? ` — ${s.strand_name}` : ''}
                      </option>
                    ))}
                  </select>
                  <p className="text-[11px] text-gray-400 mt-1">
                    The students take the strand and year level of the section they are
                    moved into.
                  </p>
                </div>
              </div>

              <label className="flex items-center gap-2 text-xs text-gray-600">
                <input type="checkbox" checked={bulkIncludeDropouts}
                  onChange={e => { setBulkIncludeDropouts(e.target.checked); setBulkPreview(null) }} />
                Include dropped-out students (excluded by default)
              </label>

              <div className="flex gap-2">
                <ActionButton icon={Search} size="sm" onClick={handleBulkPreview} loading={bulkLoading}>Preview</ActionButton>
                {bulkPreview && (
                  <button onClick={() => {
                    const sel = {}
                    ;[...(bulkPreview.moving || []), ...(bulkPreview.staying || [])].forEach(s => { sel[s.id] = true })
                    setBulkSelected(sel)
                  }} className="px-3 py-2 text-xs font-medium rounded-lg border border-gray-200 bg-gray-50 text-gray-700 hover:bg-gray-100">
                    Select all
                  </button>
                )}
              </div>

              {bulkPreview && (
                <div className="border border-gray-100 rounded-xl overflow-hidden">
                  <div className="px-4 py-2.5 bg-gray-50 border-b border-gray-100 flex items-center justify-between text-xs">
                    <span className="text-gray-600">
                      <strong className="text-amber-600">{bulkPreview.moving?.length || 0}</strong> will move ·{' '}
                      <strong className="text-green-600">{bulkPreview.staying?.length || 0}</strong> already in section
                      {bulkPreview.excluded_dropouts > 0 && (
                        <span className="text-gray-400"> · {bulkPreview.excluded_dropouts} dropouts excluded</span>
                      )}
                    </span>
                  </div>
                  <div className="max-h-64 overflow-y-auto">
                    <table className="w-full text-sm">
                      <thead className="bg-gray-50 text-xs text-gray-500">
                        <tr>
                          <th className="px-3 py-2 text-left w-10">
                            <input type="checkbox"
                              checked={[...(bulkPreview.moving || []), ...(bulkPreview.staying || [])].every(s => bulkSelected[s.id])}
                              onChange={e => {
                                const sel = {}
                                ;[...(bulkPreview.moving || []), ...(bulkPreview.staying || [])].forEach(s => { sel[s.id] = e.target.checked })
                                setBulkSelected(sel)
                              }} />
                          </th>
                          <th className="px-3 py-2 text-left">Name</th>
                          <th className="px-3 py-2 text-left">LRN</th>
                          <th className="px-3 py-2 text-left">Current Section</th>
                          <th className="px-3 py-2 text-left">Result</th>
                        </tr>
                      </thead>
                      <tbody>
                        {[...(bulkPreview.moving || []), ...(bulkPreview.staying || [])].map(s => (
                          <tr key={s.id} className="border-t border-gray-100">
                            <td className="px-3 py-2">
                              <input type="checkbox" checked={!!bulkSelected[s.id]}
                                onChange={e => setBulkSelected({ ...bulkSelected, [s.id]: e.target.checked })} />
                            </td>
                            <td className="px-3 py-2 font-medium text-gray-800">
                              {s.last_name}, {s.first_name}
                              {s.status === 'Drop-out' && <span className="ml-1.5 text-xs text-red-500">(dropout)</span>}
                            </td>
                            <td className="px-3 py-2 text-gray-500">{s.lrn || 'N/A'}</td>
                            <td className="px-3 py-2 text-gray-600">{s.section || '—'}</td>
                            <td className="px-3 py-2">
                              {s.already_in_target
                                ? <span className="text-xs font-medium text-green-600">Already here</span>
                                : <span className="text-xs font-medium text-amber-600">Will move</span>}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </div>

            <div className="px-6 py-4 border-t border-gray-100 flex justify-end gap-3 sticky bottom-0 bg-white">
              <button onClick={() => setShowBulk(false)}
                className="px-4 py-2.5 text-sm font-medium text-gray-700 bg-gray-100 hover:bg-gray-200 rounded-xl">Cancel</button>
              <ActionButton onClick={handleBulkApply} loading={bulkSaving}
                disabled={!bulkPreview || !Object.values(bulkSelected).some(Boolean)}>
                Confirm Assignment
              </ActionButton>
            </div>
          </div>
        </div>
      )}

      {toast && (
        <div className={`fixed bottom-6 left-6 z-50 px-5 py-3 rounded-xl shadow-lg text-sm font-medium text-white transition-all animate-slide-up flex items-center gap-2 ${toast.type === 'error' ? 'bg-red-600' : 'bg-gray-800'}`}>
          {toast.type === 'error' ? <AlertCircle size={16} /> : <Check size={16} />}
          {toast.message}
        </div>
      )}

      <style>{`
        @keyframes slide-up { from { opacity: 0; transform: translateY(12px); } to { opacity: 1; transform: translateY(0); } }
        .animate-slide-up { animation: slide-up 0.3s ease-out; }
      `}</style>
    </div>
  )
}
