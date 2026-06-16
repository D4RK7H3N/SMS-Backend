import { useState, useEffect, useMemo } from 'react'
import PageHeader from '../components/PageHeader'
import ActionButton from '../components/ActionButton'
import { financeAPI, studentsAPI } from '../services/api'
import {
  Search, Plus, Download, GraduationCap, Receipt, AlertCircle,
  Loader2, Check, X, Eye, Edit, Trash2, AlertTriangle,
  ChevronLeft, ChevronRight, Filter, CreditCard,
  Banknote, Calendar, User, BookOpen, Loader, Clock
} from 'lucide-react'
import PesoSign from '../components/PesoSign'

const ITEMS_PER_PAGE = 10
const gradeLevels = ['Grade 11', 'Grade 12', '1st Year Bundled', '2nd Year Bundled']
const paymentMethods = ['Cash', 'GCash', 'Bank Transfer']
const statusFilters = [
  { value: 'all', label: 'All Status' },
  { value: 'paid', label: 'Fully Paid' },
  { value: 'partial', label: 'Partial' },
  { value: 'unpaid', label: 'Unpaid' }
]
const schoolYears = () => {
  const current = new Date().getFullYear()
  return [`${current}-${current + 1}`, `${current - 1}-${current}`, `${current - 2}-${current - 1}`]
}

export default function TuitionPage() {
  const [loading, setLoading] = useState(true)
  const [tuitionRecords, setTuitionRecords] = useState([])
  const [filteredTuition, setFilteredTuition] = useState([])
  const [students, setStudents] = useState([])
  const [toast, setToast] = useState(null)

  const [search, setSearch] = useState('')
  const [selectedStatus, setSelectedStatus] = useState('all')
  const [selectedGrade, setSelectedGrade] = useState('')
  const [selectedYear, setSelectedYear] = useState('all')
  const [currentPage, setCurrentPage] = useState(1)

  const [showAddModal, setShowAddModal] = useState(false)
  const [showEditModal, setShowEditModal] = useState(false)
  const [showViewModal, setShowViewModal] = useState(false)
  const [editingRecord, setEditingRecord] = useState(null)
  const [viewingRecord, setViewingRecord] = useState(null)
  const [selectedStudent, setSelectedStudent] = useState(null)
  const [studentSearch, setStudentSearch] = useState('')
  const [studentDropdownOpen, setStudentDropdownOpen] = useState(false)

  const [tuitionForm, setTuitionForm] = useState({
    student_id: '', school_year: schoolYears()[0], total_tuition: '',
    amount_paid: '', payment_date: new Date().toISOString().split('T')[0],
    payment_method: 'Cash', notes: ''
  })
  const [formError, setFormError] = useState(null)
  const [saving, setSaving] = useState(false)

  const [deleteConfirm, setDeleteConfirm] = useState(null)
  const [deleting, setDeleting] = useState(false)

  const showToast = (message, type = 'success') => {
    setToast({ message, type })
    setTimeout(() => setToast(null), 3500)
  }

  const fetchData = async () => {
    try {
      setLoading(true)
      const [tuitionData, studentsData] = await Promise.all([
        financeAPI.getTuition().catch(() => []),
        studentsAPI.getAll().catch(() => [])
      ])

      const allTuition = Array.isArray(tuitionData) ? tuitionData : (tuitionData.results || [])
      const allStudents = Array.isArray(studentsData) ? studentsData : (studentsData.results || [])

      const studentMap = {}
      allStudents.forEach(s => {
        studentMap[s.id] = {
          id: s.id,
          name: `${s.first_name || ''} ${s.last_name || ''}`.trim(),
          lrn: s.lrn,
          grade: s.current_grade_level || s.grade || '',
          section: s.section || '',
          gender: s.gender || '',
          birthday: s.date_of_birth || '',
          address: s.address || '',
          contact: s.contact_number || s.phone || '',
          guardian: s.guardian_name || '',
          guardian_contact: s.guardian_contact || '',
        }
      })

      const records = allTuition.map(t => {
        const total = parseFloat(t.total_tuition || t.tuition_fee || 0)
        const paid = parseFloat(t.amount_paid || 0)
        const balance = total - paid
        let status = 'unpaid'
        if (total > 0 && paid >= total) status = 'paid'
        else if (paid > 0) status = 'partial'
        const student = studentMap[t.student_id] || {}
        return {
          ...t,
          id: t.id,
          student_id: t.student_id,
          studentName: student.name || t.student_name || 'N/A',
          lrn: student.lrn || t.lrn || 'N/A',
          grade: student.grade || 'N/A',
          section: student.section || 'N/A',
          total_tuition: total,
          amount_paid: paid,
          balance,
          status,
          school_year: t.school_year || new Date().getFullYear().toString(),
          payment_date: t.payment_date || null,
          payment_method: t.payment_method || 'Cash',
          notes: t.notes || '',
          student: student,
        }
      })

      setTuitionRecords(records)
      setStudents(allStudents)
    } catch (error) {
      console.error('Error fetching tuition data:', error)
      showToast('Failed to load tuition records', 'error')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { fetchData() }, [])

  useEffect(() => { applyFilters() }, [search, selectedStatus, selectedGrade, selectedYear, tuitionRecords])

  const applyFilters = () => {
    let filtered = [...tuitionRecords]

    if (search) {
      const q = search.toLowerCase()
      filtered = filtered.filter(t =>
        (t.studentName || '').toLowerCase().includes(q) ||
        (t.lrn || '').toLowerCase().includes(q)
      )
    }
    if (selectedStatus !== 'all') filtered = filtered.filter(t => t.status === selectedStatus)
    if (selectedGrade) filtered = filtered.filter(t => t.grade === selectedGrade)
    if (selectedYear !== 'all') filtered = filtered.filter(t => t.school_year === selectedYear)

    filtered.sort((a, b) => (a.studentName || '').localeCompare(b.studentName || ''))
    setFilteredTuition(filtered)
    setCurrentPage(1)
  }

  const resetFilters = () => {
    setSearch('')
    setSelectedStatus('all')
    setSelectedGrade('')
    setSelectedYear('all')
  }

  const paginatedTuition = useMemo(() => {
    const start = (currentPage - 1) * ITEMS_PER_PAGE
    return filteredTuition.slice(start, start + ITEMS_PER_PAGE)
  }, [filteredTuition, currentPage])

  const totalPages = Math.ceil(filteredTuition.length / ITEMS_PER_PAGE)

  const stats = useMemo(() => {
    const totalCollected = filteredTuition.reduce((sum, t) => sum + t.amount_paid, 0)
    const totalOutstanding = filteredTuition.reduce((sum, t) => sum + t.balance, 0)
    const fullyPaid = filteredTuition.filter(t => t.status === 'paid').length
    const partiallyPaid = filteredTuition.filter(t => t.status === 'partial').length
    return { totalCollected, totalOutstanding, fullyPaid, partiallyPaid }
  }, [filteredTuition])

  const statCards = [
    { label: 'Total Tuition Collected', value: `₱${stats.totalCollected.toLocaleString()}`, icon: Receipt, statBg: 'bg-green-50', iconBg: 'bg-green-100', iconColor: 'text-green-600' },
    { label: 'Total Outstanding Balance', value: `₱${stats.totalOutstanding.toLocaleString()}`, icon: AlertCircle, statBg: 'bg-red-50', iconBg: 'bg-red-100', iconColor: 'text-red-600' },
    { label: 'Fully Paid Students', value: stats.fullyPaid, icon: GraduationCap, statBg: 'bg-blue-50', iconBg: 'bg-blue-100', iconColor: 'text-blue-600' },
    { label: 'Partially Paid Students', value: stats.partiallyPaid, icon: Clock, statBg: 'bg-amber-50', iconBg: 'bg-amber-100', iconColor: 'text-amber-600' },
  ]

  const computedBalance = (parseFloat(tuitionForm.total_tuition) || 0) - (parseFloat(tuitionForm.amount_paid) || 0)

  const filteredStudentOptions = useMemo(() => {
    if (!studentSearch.trim()) return students.slice(0, 20)
    const q = studentSearch.toLowerCase()
    return students.filter(s => {
      const name = `${s.first_name || ''} ${s.last_name || ''}`.toLowerCase()
      return name.includes(q) || (s.lrn || '').toLowerCase().includes(q)
    }).slice(0, 20)
  }, [studentSearch, students])

  const resetForm = () => {
    setTuitionForm({
      student_id: '', school_year: schoolYears()[0], total_tuition: '',
      amount_paid: '', payment_date: new Date().toISOString().split('T')[0],
      payment_method: 'Cash', notes: ''
    })
    setStudentSearch('')
    setSelectedStudent(null)
    setStudentDropdownOpen(false)
    setFormError(null)
    setEditingRecord(null)
  }

  const handleOpenAdd = () => {
    resetForm()
    setShowAddModal(true)
  }

  const handleOpenEdit = (record) => {
    setEditingRecord(record)
    const student = record.student || {}
    setSelectedStudent({ id: record.student_id, name: record.studentName, lrn: record.lrn })
    setStudentSearch(record.studentName)
    setTuitionForm({
      student_id: record.student_id,
      school_year: record.school_year || schoolYears()[0],
      total_tuition: record.total_tuition.toString(),
      amount_paid: record.amount_paid.toString(),
      payment_date: record.payment_date || new Date().toISOString().split('T')[0],
      payment_method: record.payment_method || 'Cash',
      notes: record.notes || ''
    })
    setFormError(null)
    setShowEditModal(true)
  }

  const handleCloseModal = () => {
    setShowAddModal(false)
    setShowEditModal(false)
    resetForm()
  }

  const handleSelectStudent = (student) => {
    setSelectedStudent({ id: student.id, name: `${student.first_name || ''} ${student.last_name || ''}`.trim(), lrn: student.lrn })
    setStudentSearch(`${student.first_name || ''} ${student.last_name || ''}`.trim())
    setTuitionForm(prev => ({ ...prev, student_id: student.id }))
    setStudentDropdownOpen(false)
  }

  const validateForm = () => {
    if (!tuitionForm.student_id) { setFormError('Please select a student'); return false }
    if (!tuitionForm.total_tuition || parseFloat(tuitionForm.total_tuition) <= 0) { setFormError('Total tuition must be greater than 0'); return false }
    const amountPaid = parseFloat(tuitionForm.amount_paid) || 0
    if (amountPaid < 0) { setFormError('Amount paid cannot be negative'); return false }
    if (amountPaid > parseFloat(tuitionForm.total_tuition)) { setFormError('Amount paid cannot exceed total tuition'); return false }
    return true
  }

  const handleSaveTuition = async () => {
    if (!validateForm()) return
    setSaving(true)
    setFormError(null)
    try {
      const payload = {
        student_id: parseInt(tuitionForm.student_id),
        school_year: tuitionForm.school_year,
        total_tuition: parseFloat(tuitionForm.total_tuition),
        amount_paid: parseFloat(tuitionForm.amount_paid) || 0,
        payment_date: tuitionForm.payment_date,
        payment_method: tuitionForm.payment_method.toLowerCase().replace(' ', '_'),
        notes: tuitionForm.notes
      }
      if (editingRecord) {
        await financeAPI.updateTuition(editingRecord.id, payload)
        showToast('Tuition record updated successfully')
      } else {
        await financeAPI.createTuition(payload)
        showToast('Tuition record created successfully')
      }
      handleCloseModal()
      fetchData()
    } catch (err) {
      console.error('Save tuition error:', err)
      setFormError(err?.response?.data?.error || err?.response?.data?.detail || 'Failed to save tuition record')
    } finally {
      setSaving(false)
    }
  }

  const handleDeleteRecord = async () => {
    setDeleting(true)
    try {
      await financeAPI.deleteTuition(deleteConfirm.id)
      setDeleteConfirm(null)
      showToast('Tuition record deleted successfully')
      fetchData()
    } catch (err) {
      console.error('Delete error:', err)
      showToast('Failed to delete tuition record', 'error')
    } finally {
      setDeleting(false)
    }
  }

  const handleViewRecord = (record) => {
    setViewingRecord(record)
    setShowViewModal(true)
  }

  const handleExportCSV = () => {
    const headers = ['LRN', 'Student Name', 'Grade Level', 'School Year', 'Total Tuition', 'Amount Paid', 'Remaining Balance', 'Status', 'Last Payment Date']
    const rows = filteredTuition.map(t => [
      t.lrn,
      t.studentName,
      t.grade,
      t.school_year || 'N/A',
      t.total_tuition.toLocaleString(),
      t.amount_paid.toLocaleString(),
      t.balance.toLocaleString(),
      t.status,
      t.payment_date || 'N/A'
    ])
    const csvContent = [headers, ...rows].map(r => r.map(v => `"${v}"`).join(',')).join('\n')
    const blob = new Blob(['\uFEFF' + csvContent], { type: 'text/csv;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `tuition_records_${new Date().toISOString().split('T')[0]}.csv`
    a.click()
    URL.revokeObjectURL(url)
    showToast('Tuition records exported successfully')
  }

  const getStatusBadge = (status) => {
    if (status === 'paid') return <span className="px-2.5 py-1 text-xs font-semibold rounded-full bg-green-100 text-green-700">Fully Paid</span>
    if (status === 'partial') return <span className="px-2.5 py-1 text-xs font-semibold rounded-full bg-yellow-100 text-yellow-700">Partial</span>
    if (status === 'unpaid') return <span className="px-2.5 py-1 text-xs font-semibold rounded-full bg-red-100 text-red-700">Unpaid</span>
    return <span className="px-2.5 py-1 text-xs font-semibold rounded-full bg-gray-100 text-gray-600">{status}</span>
  }

  const getProgressColor = (record) => {
    if (record.status === 'paid') return 'bg-green-500'
    if (record.status === 'partial') return 'bg-yellow-500'
    return 'bg-red-500'
  }

  const getBalanceColor = (balance) => {
    if (balance <= 0) return 'text-green-600'
    return 'text-red-600'
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center h-64">
        <Loader2 className="animate-spin text-blue-600" size={40} />
      </div>
    )
  }

  return (
    <div>
      <PageHeader
        title="Tuition"
        subtitle="Student tuition management"
        breadcrumbs={[{ label: 'Dashboard', href: '/' }, { label: 'Finance' }, { label: 'Tuition' }]}
        actions={
          <div className="flex flex-wrap gap-2">
            <ActionButton icon={Download} variant="outline" size="sm" onClick={handleExportCSV}>Export CSV</ActionButton>
            <ActionButton icon={Plus} size="sm" onClick={handleOpenAdd}>Add Tuition</ActionButton>
          </div>
        }
      />

      <div className="flex flex-row justify-between gap-4 mb-5">
        {statCards.map((stat, index) => (
          <div key={index} className={`${stat.statBg} rounded-2xl p-4 flex-1 border border-transparent`}>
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
        <div className="flex items-center justify-between mb-4">
          <h3 className="font-semibold text-gray-800 text-sm flex items-center gap-2">
            <Filter size={14} className="text-blue-600" /> Filters
          </h3>
          {(search || selectedStatus !== 'all' || selectedGrade || selectedYear !== 'all') && (
            <button onClick={resetFilters} className="text-xs text-gray-500 hover:text-gray-700 flex items-center gap-1">
              <X size={12} /> Reset
            </button>
          )}
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          <div className="relative">
            <Search size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400" />
            <input type="text" placeholder="Search student or LRN..." value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="w-full pl-9 pr-4 py-2.5 border border-gray-200 rounded-xl text-sm bg-gray-50 text-gray-900" />
          </div>
          <select value={selectedStatus} onChange={(e) => setSelectedStatus(e.target.value)}
            className="px-3 py-2.5 border border-gray-200 rounded-xl text-sm bg-gray-50 text-gray-900">
            {statusFilters.map(s => <option key={s.value} value={s.value}>{s.label}</option>)}
          </select>
          <select value={selectedGrade} onChange={(e) => setSelectedGrade(e.target.value)}
            className="px-3 py-2.5 border border-gray-200 rounded-xl text-sm bg-gray-50 text-gray-900">
            <option value="">All Grades</option>
            {gradeLevels.map(g => <option key={g} value={g}>{g}</option>)}
          </select>
          <select value={selectedYear} onChange={(e) => setSelectedYear(e.target.value)}
            className="px-3 py-2.5 border border-gray-200 rounded-xl text-sm bg-gray-50 text-gray-900">
            <option value="all">All Years</option>
            {schoolYears().map(y => <option key={y} value={y}>{y}</option>)}
          </select>
        </div>
      </div>

      <div className="bg-white rounded-2xl border border-gray-100 overflow-hidden">
        {filteredTuition.length === 0 ? (
          <div className="flex flex-col items-center justify-center py-16">
            <div className="w-16 h-16 bg-gray-100 rounded-2xl flex items-center justify-center mb-4">
              <GraduationCap size={28} className="text-gray-400" />
            </div>
            <p className="text-gray-600 font-medium text-lg mb-1">No tuition records found</p>
            <p className="text-gray-400 text-sm mb-5">
              {search || selectedStatus !== 'all' || selectedGrade ? 'Try adjusting your search or filters' : 'Add your first tuition record'}
            </p>
            {!search && selectedStatus === 'all' && !selectedGrade && (
              <ActionButton icon={Plus} onClick={handleOpenAdd}>Add Tuition Record</ActionButton>
            )}
          </div>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[1000px]">
                <thead className="bg-gray-50 border-b border-gray-100">
                  <tr className="text-left text-xs font-semibold text-gray-400 uppercase tracking-wider">
                    <th className="px-4 py-3.5">LRN</th>
                    <th className="px-4 py-3.5">Student Name</th>
                    <th className="px-4 py-3.5 hidden sm:table-cell">Grade</th>
                    <th className="px-4 py-3.5 hidden md:table-cell">School Year</th>
                    <th className="px-4 py-3.5 text-right">Total Tuition</th>
                    <th className="px-4 py-3.5 text-right hidden sm:table-cell">Amount Paid</th>
                    <th className="px-4 py-3.5 text-right">Balance</th>
                    <th className="px-4 py-3.5 text-center">Status</th>
                    <th className="px-4 py-3.5 text-center hidden lg:table-cell">Progress</th>
                    <th className="px-4 py-3.5 text-center">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-50 text-sm">
                  {paginatedTuition.map((record) => {
                    const progress = record.total_tuition > 0 ? Math.min(100, (record.amount_paid / record.total_tuition) * 100) : 0
                    return (
                      <tr key={record.id} className="hover:bg-gray-50 transition-colors group">
                        <td className="px-4 py-3.5">
                          <span className="font-mono text-xs bg-gray-100 px-2 py-1 rounded-lg text-gray-600">{record.lrn}</span>
                        </td>
                        <td className="px-4 py-3.5">
                          <div className="flex items-center gap-2">
                            <div className="w-8 h-8 bg-gradient-to-br from-blue-500 to-blue-600 rounded-xl flex items-center justify-center text-white text-xs font-semibold shrink-0">
                              {(record.studentName || '?')[0]?.toUpperCase()}
                            </div>
                            <span className="font-medium text-gray-800">{record.studentName}</span>
                          </div>
                        </td>
                        <td className="px-4 py-3.5 hidden sm:table-cell text-gray-600">{record.grade}</td>
                        <td className="px-4 py-3.5 hidden md:table-cell text-gray-600">{record.school_year || 'N/A'}</td>
                        <td className="px-4 py-3.5 text-right font-semibold text-gray-800">₱{record.total_tuition.toLocaleString()}</td>
                        <td className="px-4 py-3.5 text-right text-green-600 hidden sm:table-cell">₱{record.amount_paid.toLocaleString()}</td>
                        <td className="px-4 py-3.5 text-right">
                          <span className={`font-semibold ${getBalanceColor(record.balance)}`}>₱{record.balance.toLocaleString()}</span>
                        </td>
                        <td className="px-4 py-3.5 text-center">{getStatusBadge(record.status)}</td>
                        <td className="px-4 py-3.5 hidden lg:table-cell">
                          <div className="flex items-center gap-2">
                            <div className="flex-1 bg-gray-100 rounded-full h-1.5 max-w-[80px]">
                              <div className={`h-1.5 rounded-full ${getProgressColor(record)}`} style={{ width: `${progress}%` }} />
                            </div>
                            <span className="text-xs text-gray-400 w-8 text-right">{Math.round(progress)}%</span>
                          </div>
                        </td>
                        <td className="px-4 py-3.5">
                          <div className="flex items-center justify-center gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
                            <button onClick={() => handleViewRecord(record)}
                              className="p-2 hover:bg-blue-50 rounded-lg text-blue-600 transition-colors" title="View">
                              <Eye size={15} />
                            </button>
                            <button onClick={() => handleOpenEdit(record)}
                              className="p-2 hover:bg-gray-100 rounded-lg text-gray-400 hover:text-gray-600 transition-colors" title="Edit">
                              <Edit size={15} />
                            </button>
                            <button onClick={() => setDeleteConfirm(record)}
                              className="p-2 hover:bg-red-50 rounded-lg text-red-600 transition-colors" title="Delete">
                              <Trash2 size={15} />
                            </button>
                          </div>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
            {totalPages > 1 && (
              <div className="px-4 py-3 border-t border-gray-100 flex items-center justify-between">
                <p className="text-xs text-gray-500">
                  Showing {(currentPage - 1) * ITEMS_PER_PAGE + 1}-{Math.min(currentPage * ITEMS_PER_PAGE, filteredTuition.length)} of {filteredTuition.length}
                </p>
                <div className="flex items-center gap-1">
                  <button onClick={() => setCurrentPage(p => Math.max(1, p - 1))} disabled={currentPage === 1}
                    className="p-2 rounded-lg hover:bg-gray-100 disabled:opacity-50 disabled:cursor-not-allowed text-gray-600">
                    <ChevronLeft size={16} />
                  </button>
                  {Array.from({ length: totalPages }, (_, i) => i + 1).map(page => (
                    <button key={page} onClick={() => setCurrentPage(page)}
                      className={`w-8 h-8 rounded-lg text-xs font-medium transition-colors ${page === currentPage ? 'bg-blue-600 text-white' : 'hover:bg-gray-100 text-gray-600'}`}>
                      {page}
                    </button>
                  ))}
                  <button onClick={() => setCurrentPage(p => Math.min(totalPages, p + 1))} disabled={currentPage === totalPages}
                    className="p-2 rounded-lg hover:bg-gray-100 disabled:opacity-50 disabled:cursor-not-allowed text-gray-600">
                    <ChevronRight size={16} />
                  </button>
                </div>
              </div>
            )}
          </>
        )}
      </div>

      {(showAddModal || showEditModal) && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          <div className="absolute inset-0 bg-black/40 backdrop-blur-sm" onClick={handleCloseModal} />
          <div className="relative bg-white rounded-2xl shadow-2xl z-10 w-full max-w-lg max-h-[90vh] overflow-y-auto">
            <div className="sticky top-0 bg-white border-b border-gray-100 px-6 py-4 flex items-center justify-between rounded-t-2xl z-10">
              <h2 className="text-lg font-semibold text-gray-900 flex items-center gap-2">
                <PesoSign size={18} className="text-blue-600" />
                {editingRecord ? 'Edit Tuition Record' : 'Add Tuition Record'}
              </h2>
              <button onClick={handleCloseModal} className="w-8 h-8 flex items-center justify-center rounded-lg hover:bg-gray-100 text-gray-400 hover:text-gray-600 transition-colors">
                <X size={18} />
              </button>
            </div>
            <div className="p-6">
              {formError && (
                <div className="mb-4 p-3 bg-red-50 border border-red-200 rounded-xl text-sm text-red-600 flex items-center gap-2">
                  <AlertTriangle size={16} /> {formError}
                </div>
              )}

              {!editingRecord && (
                <div className="mb-4">
                  <label className="block text-xs font-medium text-gray-500 mb-1">Student <span className="text-red-500">*</span></label>
                  <div className="relative">
                    <input type="text" placeholder="Search student by name or LRN..."
                      value={studentSearch}
                      onChange={(e) => { setStudentSearch(e.target.value); setStudentDropdownOpen(true); setTuitionForm(prev => ({ ...prev, student_id: '' })) }}
                      onFocus={() => setStudentDropdownOpen(true)}
                      className="w-full px-3 py-2.5 border border-gray-200 rounded-xl text-sm bg-gray-50 text-gray-900" />
                    {studentDropdownOpen && (
                      <div className="absolute z-20 w-full mt-1 bg-white border border-gray-200 rounded-xl shadow-lg max-h-48 overflow-y-auto">
                        {filteredStudentOptions.length === 0 ? (
                          <div className="p-3 text-sm text-gray-500 text-center">No students found</div>
                        ) : (
                          filteredStudentOptions.map(s => (
                            <button key={s.id} onClick={() => handleSelectStudent(s)}
                              className="w-full text-left px-3 py-2.5 hover:bg-gray-50 border-b border-gray-50 last:border-0">
                              <p className="font-medium text-gray-800 text-sm">{s.first_name} {s.last_name}</p>
                              <p className="text-xs text-gray-400">LRN: {s.lrn || 'N/A'} · {s.current_grade_level || s.grade || 'No grade'}</p>
                            </button>
                          ))
                        )}
                      </div>
                    )}
                  </div>
                  {selectedStudent && (
                    <div className="mt-2 p-2 bg-blue-50 rounded-lg flex items-center gap-2">
                      <Check size={14} className="text-blue-600" />
                      <span className="text-sm text-blue-700">Selected: <strong>{selectedStudent.name}</strong> (LRN: {selectedStudent.lrn || 'N/A'})</span>
                    </div>
                  )}
                </div>
              )}

              {editingRecord && (
                <div className="mb-4 p-3 bg-blue-50 rounded-xl flex items-center gap-2">
                  <User size={14} className="text-blue-600" />
                  <span className="text-sm text-blue-700">
                    <strong>{viewingRecord?.studentName || editingRecord.studentName}</strong> (LRN: {editingRecord.lrn})
                  </span>
                </div>
              )}

              <div className="space-y-4">
                <div>
                  <label className="block text-xs font-medium text-gray-500 mb-1">School Year</label>
                  <select value={tuitionForm.school_year}
                    onChange={(e) => setTuitionForm({ ...tuitionForm, school_year: e.target.value })}
                    className="w-full px-3 py-2.5 border border-gray-200 rounded-xl text-sm bg-gray-50 text-gray-900">
                    {schoolYears().map(y => <option key={y} value={y}>{y}</option>)}
                  </select>
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs font-medium text-gray-500 mb-1">Total Tuition (₱) <span className="text-red-500">*</span></label>
                    <input type="number" min="0" step="0.01" placeholder="0.00"
                      value={tuitionForm.total_tuition}
                      onChange={(e) => setTuitionForm({ ...tuitionForm, total_tuition: e.target.value })}
                      className="w-full px-3 py-2.5 border border-gray-200 rounded-xl text-sm bg-gray-50 text-gray-900" />
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-gray-500 mb-1">Amount Paid (₱)</label>
                    <input type="number" min="0" step="0.01" placeholder="0.00"
                      value={tuitionForm.amount_paid}
                      onChange={(e) => setTuitionForm({ ...tuitionForm, amount_paid: e.target.value })}
                      className="w-full px-3 py-2.5 border border-gray-200 rounded-xl text-sm bg-gray-50 text-gray-900" />
                  </div>
                </div>

                {(parseFloat(tuitionForm.total_tuition) > 0 || parseFloat(tuitionForm.amount_paid) > 0) && (
                  <div className={`p-3 rounded-xl ${computedBalance <= 0 ? 'bg-green-50' : 'bg-blue-50'}`}>
                    <div className="flex items-center justify-between">
                      <span className={`text-sm font-medium ${computedBalance <= 0 ? 'text-green-700' : 'text-blue-700'}`}>
                        Remaining Balance
                      </span>
                      <span className={`font-bold text-lg ${computedBalance <= 0 ? 'text-green-700' : 'text-blue-700'}`}>
                        ₱{computedBalance.toLocaleString()}
                      </span>
                    </div>
                  </div>
                )}

                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs font-medium text-gray-500 mb-1">Payment Date</label>
                    <input type="date"
                      value={tuitionForm.payment_date}
                      onChange={(e) => setTuitionForm({ ...tuitionForm, payment_date: e.target.value })}
                      className="w-full px-3 py-2.5 border border-gray-200 rounded-xl text-sm bg-gray-50 text-gray-900" />
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-gray-500 mb-1">Payment Method</label>
                    <select value={tuitionForm.payment_method}
                      onChange={(e) => setTuitionForm({ ...tuitionForm, payment_method: e.target.value })}
                      className="w-full px-3 py-2.5 border border-gray-200 rounded-xl text-sm bg-gray-50 text-gray-900">
                      {paymentMethods.map(m => <option key={m} value={m}>{m}</option>)}
                    </select>
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-medium text-gray-500 mb-1">Notes</label>
                  <textarea rows={2} placeholder="Any additional notes..."
                    value={tuitionForm.notes}
                    onChange={(e) => setTuitionForm({ ...tuitionForm, notes: e.target.value })}
                    className="w-full px-3 py-2.5 border border-gray-200 rounded-xl text-sm bg-gray-50 text-gray-900 resize-none" />
                </div>
              </div>
            </div>
            <div className="px-6 py-4 border-t border-gray-100 flex justify-end gap-3">
              <ActionButton variant="secondary" onClick={handleCloseModal}>Cancel</ActionButton>
              <ActionButton onClick={handleSaveTuition} loading={saving}>{editingRecord ? 'Update Record' : 'Add Record'}</ActionButton>
            </div>
          </div>
        </div>
      )}

      {showViewModal && viewingRecord && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          <div className="absolute inset-0 bg-black/40 backdrop-blur-sm" onClick={() => setShowViewModal(false)} />
          <div className="relative bg-white rounded-2xl shadow-2xl z-10 w-full max-w-lg max-h-[90vh] overflow-y-auto">
            <div className="sticky top-0 bg-white border-b border-gray-100 px-6 py-4 flex items-center justify-between rounded-t-2xl z-10">
              <h2 className="text-lg font-semibold text-gray-900 flex items-center gap-2">
                <Eye size={18} className="text-blue-600" /> Tuition Details
              </h2>
              <button onClick={() => setShowViewModal(false)} className="w-8 h-8 flex items-center justify-center rounded-lg hover:bg-gray-100 text-gray-400 hover:text-gray-600 transition-colors">
                <X size={18} />
              </button>
            </div>
            <div className="p-6">
              <div className="flex items-center gap-4 mb-6">
                <div className="w-14 h-14 bg-gradient-to-br from-blue-500 to-blue-600 rounded-2xl flex items-center justify-center text-white font-bold text-lg">
                  {(viewingRecord.studentName || '?')[0]?.toUpperCase()}
                </div>
                <div>
                  <p className="font-semibold text-gray-900 text-lg">{viewingRecord.studentName}</p>
                  <p className="text-sm text-gray-500">LRN: {viewingRecord.lrn}</p>
                </div>
              </div>

              <div className="space-y-3 mb-6">
                <div className="flex items-center justify-between py-2 border-b border-gray-100">
                  <span className="text-sm text-gray-500 flex items-center gap-2"><BookOpen size={13} /> Grade Level</span>
                  <span className="text-sm font-medium text-gray-800">{viewingRecord.grade}</span>
                </div>
                <div className="flex items-center justify-between py-2 border-b border-gray-100">
                  <span className="text-sm text-gray-500 flex items-center gap-2"><Calendar size={13} /> School Year</span>
                  <span className="text-sm font-medium text-gray-800">{viewingRecord.school_year || 'N/A'}</span>
                </div>
                <div className="flex items-center justify-between py-2 border-b border-gray-100">
                  <span className="text-sm text-gray-500 flex items-center gap-2"><CreditCard size={13} /> Payment Method</span>
                  <span className="text-sm font-medium text-gray-800">{viewingRecord.payment_method || 'N/A'}</span>
                </div>
                {viewingRecord.payment_date && (
                  <div className="flex items-center justify-between py-2 border-b border-gray-100">
                    <span className="text-sm text-gray-500 flex items-center gap-2"><Calendar size={13} /> Last Payment Date</span>
                    <span className="text-sm font-medium text-gray-800">{new Date(viewingRecord.payment_date).toLocaleDateString()}</span>
                  </div>
                )}
              </div>

              <div className="bg-gray-50 rounded-xl p-4 mb-4">
                <h4 className="text-sm font-semibold text-gray-700 mb-3 flex items-center gap-2">
                  <PesoSign size={14} className="text-blue-600" /> Tuition Summary
                </h4>
                <div className="grid grid-cols-3 gap-3 text-center mb-4">
                  <div>
                    <p className="text-xs text-gray-500 mb-1">Total Tuition</p>
                    <p className="text-base font-bold text-gray-800">₱{viewingRecord.total_tuition?.toLocaleString() || 0}</p>
                  </div>
                  <div>
                    <p className="text-xs text-gray-500 mb-1">Amount Paid</p>
                    <p className="text-base font-bold text-green-600">₱{viewingRecord.amount_paid?.toLocaleString() || 0}</p>
                  </div>
                  <div>
                    <p className="text-xs text-gray-500 mb-1">Balance</p>
                    <p className={`text-base font-bold ${viewingRecord.balance > 0 ? 'text-red-600' : 'text-green-600'}`}>
                      ₱{viewingRecord.balance?.toLocaleString() || 0}
                    </p>
                  </div>
                </div>

                <div className="mb-2 flex items-center justify-between text-xs text-gray-500">
                  <span>Payment Progress</span>
                  <span>{viewingRecord.total_tuition > 0 ? Math.round((viewingRecord.amount_paid / viewingRecord.total_tuition) * 100) : 0}%</span>
                </div>
                <div className="w-full bg-gray-200 rounded-full h-2.5">
                  <div className={`h-2.5 rounded-full transition-all ${getProgressColor(viewingRecord)}`}
                    style={{ width: `${viewingRecord.total_tuition > 0 ? (viewingRecord.amount_paid / viewingRecord.total_tuition) * 100 : 0}%` }} />
                </div>
                <div className="mt-3 flex justify-center">{getStatusBadge(viewingRecord.status)}</div>
              </div>

              {viewingRecord.notes && (
                <div className="bg-blue-50 rounded-xl p-3">
                  <p className="text-xs text-blue-600 font-medium mb-1">Notes</p>
                  <p className="text-sm text-blue-700">{viewingRecord.notes}</p>
                </div>
              )}
            </div>
            <div className="px-6 py-4 border-t border-gray-100 flex justify-end gap-3">
              <ActionButton variant="secondary" onClick={() => { setShowViewModal(false); handleOpenEdit(viewingRecord) }} icon={Edit} size="sm">
                Edit
              </ActionButton>
              <ActionButton variant="secondary" onClick={() => setShowViewModal(false)}>Close</ActionButton>
            </div>
          </div>
        </div>
      )}

      {deleteConfirm && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          <div className="absolute inset-0 bg-black/40 backdrop-blur-sm" onClick={() => setDeleteConfirm(null)} />
          <div className="relative bg-white rounded-2xl shadow-2xl p-6 z-10 w-full max-w-sm">
            <div className="w-14 h-14 bg-red-100 rounded-2xl flex items-center justify-center mb-4 mx-auto">
              <Trash2 size={24} className="text-red-600" />
            </div>
            <h2 className="text-lg font-semibold text-gray-900 text-center mb-2">Delete Tuition Record?</h2>
            <p className="text-sm text-gray-500 text-center mb-5">
              Are you sure you want to delete this tuition record for <strong>{deleteConfirm.studentName}</strong>? This action cannot be undone.
            </p>
            <div className="flex gap-3">
              <button onClick={() => setDeleteConfirm(null)}
                className="flex-1 px-4 py-2.5 text-sm font-medium text-gray-700 bg-gray-100 hover:bg-gray-200 rounded-xl transition-colors">
                Cancel
              </button>
              <button onClick={handleDeleteRecord} disabled={deleting}
                className="flex-1 px-4 py-2.5 text-sm font-medium text-white bg-red-600 hover:bg-red-700 rounded-xl transition-colors disabled:opacity-50 flex items-center justify-center gap-2">
                {deleting ? <Loader2 size={16} className="animate-spin" /> : <Trash2 size={16} />} Delete
              </button>
            </div>
          </div>
        </div>
      )}

      {toast && (
        <div className={`fixed bottom-6 right-6 z-50 px-5 py-3 rounded-xl shadow-lg text-sm font-medium text-white transition-all animate-slide-up flex items-center gap-2 ${toast.type === 'error' ? 'bg-red-600' : 'bg-gray-800'}`}>
          {toast.type === 'error' ? <AlertTriangle size={16} /> : <Check size={16} />}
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