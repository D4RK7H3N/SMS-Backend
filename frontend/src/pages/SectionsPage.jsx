import { useState, useEffect } from 'react'
import PageHeader from '../components/PageHeader'
import ActionButton from '../components/ActionButton'
import { Search, Plus, Download, Loader2, X, Users, BookOpen, Layers, LayoutGrid } from 'lucide-react'
import { academicAPI } from '../services/api'

export default function SectionsPage() {
  const [sections, setSections] = useState([])
  const [loading, setLoading] = useState(true)
  const [search, setSearch] = useState('')
  const [filteredSections, setFilteredSections] = useState([])
  const [showAdd, setShowAdd] = useState(false)
  const [addForm, setAddForm] = useState({ name: '', grade_level: '', track: '' })
  const [toast, setToast] = useState(null)

  const showToast = (message, type = 'success') => {
    setToast({ message, type })
    setTimeout(() => setToast(null), 3500)
  }

  useEffect(() => {
    fetchSections()
  }, [])

  useEffect(() => {
    const filtered = sections.filter(s =>
      s.name?.toLowerCase().includes(search.toLowerCase()) ||
      s.track?.toLowerCase().includes(search.toLowerCase())
    )
    setFilteredSections(filtered)
  }, [search, sections])

  const fetchSections = async () => {
    try {
      setLoading(true)
      const data = await academicAPI.getSections()
      setSections(data.results || data || [])
    } catch (err) {
      console.error('Error fetching sections:', err)
    } finally {
      setLoading(false)
    }
  }

  const totalStudents = sections.reduce((sum, s) => sum + (s.enrolled_count || s.student_count || 0), 0)

  const statCards = [
    { label: 'Total Sections', value: sections.length, icon: LayoutGrid, statBg: 'bg-blue-50', iconBg: 'bg-blue-100', iconColor: 'text-blue-600' },
    { label: 'Total Enrolled', value: totalStudents, icon: Users, statBg: 'bg-green-50', iconBg: 'bg-green-100', iconColor: 'text-green-600' },
    { label: 'Avg per Section', value: sections.length > 0 ? Math.round(totalStudents / sections.length) : 0, icon: BookOpen, statBg: 'bg-amber-50', iconBg: 'bg-amber-100', iconColor: 'text-amber-600' },
    { label: 'Tracks', value: new Set(sections.map(s => s.track)).size, icon: Layers, statBg: 'bg-purple-50', iconBg: 'bg-purple-100', iconColor: 'text-purple-600' },
  ]

  const handleCloseModal = () => {
    setShowAdd(false)
    setAddForm({ name: '', grade_level: '', track: '' })
  }

  const handleSave = async () => {
    try {
      await academicAPI.createSection(addForm)
      handleCloseModal()
      fetchSections()
      showToast('Section created successfully')
    } catch (err) {
      console.error('Failed to add section', err)
      showToast('Failed to add section', 'error')
    }
  }

  return (
    <div>
      <PageHeader
        title="Sections"
        subtitle="Manage school sections and classes"
        breadcrumbs={[{ label: 'Dashboard', href: '/' }, { label: 'Academic' }, { label: 'Sections' }]}
        actions={
          <>
            <ActionButton icon={Download} variant="outline" size="sm">Export</ActionButton>
            <ActionButton icon={Plus} size="sm" onClick={() => setShowAdd(true)}>Add Section</ActionButton>
          </>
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
        <div className="relative">
          <Search size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400" />
          <input type="text" placeholder="Search sections by name or track..." value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="w-full pl-9 pr-4 py-2.5 border border-gray-200 rounded-xl text-sm bg-gray-50 text-gray-900" />
        </div>
      </div>

      {showAdd && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          <div className="absolute inset-0 bg-black/40 backdrop-blur-sm" onClick={handleCloseModal} />
          <div className="relative bg-white rounded-2xl shadow-2xl z-10 w-full max-w-md max-h-[90vh] overflow-y-auto">
            <div className="sticky top-0 bg-white border-b border-gray-100 px-6 py-4 flex items-center justify-between rounded-t-2xl z-10">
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
              <div>
                <label className="block text-xs font-medium text-gray-500 mb-1">Track</label>
                <input placeholder="e.g. STEM" value={addForm.track} onChange={e => setAddForm({ ...addForm, track: e.target.value })}
                  className="w-full px-3 py-2.5 border border-gray-200 rounded-xl text-sm bg-gray-50 text-gray-900" />
              </div>
            </div>
            <div className="px-6 py-4 border-t border-gray-100 flex justify-end gap-3">
              <ActionButton variant="secondary" onClick={handleCloseModal}>Cancel</ActionButton>
              <ActionButton onClick={handleSave}>Save</ActionButton>
            </div>
          </div>
        </div>
      )}

      <div className="bg-white rounded-2xl border border-gray-100 overflow-hidden">
        {loading ? (
          <div className="flex items-center justify-center py-12">
            <Loader2 size={32} className="animate-spin text-blue-600" />
            <span className="ml-2 text-gray-500">Loading sections...</span>
          </div>
        ) : filteredSections.length === 0 ? (
          <div className="text-center py-12">
            <svg className="w-12 h-12 mx-auto text-gray-300 mb-3" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 11H5m14 0a2 2 0 012 2v6a2 2 0 01-2 2H5a2 2 0 01-2-2v-6a2 2 0 012-2m14 0V9a2 2 0 00-2-2M5 11V9a2 2 0 012-2m0 0V5a2 2 0 012-2h6a2 2 0 012 2v2M7 7h10" />
            </svg>
            <p className="text-gray-500">No sections found</p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[700px]">
              <thead className="bg-gray-50 border-b">
                <tr className="text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                  <th className="px-4 py-3">Section</th>
                  <th className="px-4 py-3">Grade Level</th>
                  <th className="px-4 py-3">Track</th>
                  <th className="px-4 py-3">Enrolled</th>
                  <th className="px-4 py-3 hidden sm:table-cell">Adviser</th>
                  <th className="px-4 py-3 hidden md:table-cell">Room</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-50 text-xs sm:text-sm">
                {filteredSections.map((section) => (
                  <tr key={section.id} className="hover:bg-gray-50">
                    <td className="px-4 py-3 font-medium text-gray-800">{section.name || 'N/A'}</td>
                    <td className="px-4 py-3">{section.grade_level || 'N/A'}</td>
                    <td className="px-4 py-3">{section.track || 'N/A'}</td>
                    <td className="px-4 py-3">
                      {section.enrolled_count || section.student_count || 0}
                    </td>
                    <td className="px-4 py-3 hidden sm:table-cell">
                      {section.adviser_name || section.adviser || 'TBA'}
                    </td>
                    <td className="px-4 py-3 hidden md:table-cell">
                      {section.room || 'TBA'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
      {toast && (
        <div className={`fixed bottom-6 right-6 z-50 px-5 py-3 rounded-xl shadow-lg text-sm font-medium text-white transition-all animate-slide-up flex items-center gap-2 ${toast.type === 'error' ? 'bg-red-600' : 'bg-gray-800'}`}>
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