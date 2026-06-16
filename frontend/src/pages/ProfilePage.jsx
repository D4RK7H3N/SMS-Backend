import { useState, useEffect } from 'react'
import PageHeader from '../components/PageHeader'
import ActionButton from '../components/ActionButton'
import { Save, Loader2, User, Mail, Phone, Shield } from 'lucide-react'
import { authAPI } from '../services/api'

export default function ProfilePage() {
  const [loading, setLoading] = useState(true)
  const [profile, setProfile] = useState(null)
  const [editMode, setEditMode] = useState(false)
  const [form, setForm] = useState({
    first_name: '',
    last_name: '',
    email: '',
    phone_number: '',
  })
  const [status, setStatus] = useState({ type: '', message: '' })
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    const fetchProfile = async () => {
      try {
        const data = await authAPI.getProfile()
        setProfile(data)
        setForm({
          first_name: data.first_name || '',
          last_name: data.last_name || '',
          email: data.email || '',
          phone_number: data.phone_number || '',
        })
      } catch (error) {
        console.error('Error fetching profile:', error)
        setStatus({ type: 'error', message: 'Failed to load profile.' })
      } finally {
        setLoading(false)
      }
    }
    fetchProfile()
  }, [])

  const handleSave = async () => {
    try {
      setSaving(true)
      setStatus({ type: '', message: '' })
      const updated = await authAPI.updateProfile(form)
      setProfile(updated)
      setEditMode(false)
      setStatus({ type: 'success', message: 'Profile updated successfully.' })
    } catch (error) {
      console.error('Update failed:', error)
      setStatus({
        type: 'error',
        message: error?.response?.data?.detail || error.message || 'Unable to update profile.',
      })
    } finally {
      setSaving(false)
    }
  }

  const handleCancel = () => {
    if (profile) {
      setForm({
        first_name: profile.first_name || '',
        last_name: profile.last_name || '',
        email: profile.email || '',
        phone_number: profile.phone_number || '',
      })
    }
    setEditMode(false)
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center h-64">
        <Loader2 className="animate-spin text-blue-600" size={40} />
      </div>
    )
  }

  const initials = `${form.first_name?.[0] || ''}${form.last_name?.[0] || ''}`.toUpperCase()

  return (
    <div>
      <PageHeader
        title="Profile"
        subtitle="Your account information"
        breadcrumbs={[{ label: 'Dashboard', href: '/' }, { label: 'System' }, { label: 'Profile' }]}
        actions={
          editMode ? (
            <div className="flex items-center gap-2">
              <ActionButton variant="secondary" onClick={handleCancel} disabled={saving}>
                Cancel
              </ActionButton>
              <ActionButton icon={Save} onClick={handleSave} loading={saving}>
                Save
              </ActionButton>
            </div>
          ) : (
            <ActionButton icon={User} onClick={() => setEditMode(true)}>
              Edit Profile
            </ActionButton>
          )
        }
      />

      {status.message && (
        <div className={`mb-4 rounded-lg px-4 py-3 text-sm ${status.type === 'success' ? 'bg-green-50 text-green-700' : 'bg-red-50 text-red-700'}`}>
          {status.message}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2">
          <div className="bg-white p-6">
            <div className="flex items-center gap-4 mb-6 pb-6 border-b">
              <div className="w-20 h-20 bg-blue-100 rounded-full flex items-center justify-center text-blue-600 text-2xl font-bold">
                {initials || <User size={32} />}
              </div>
              <div>
                <h2 className="text-xl font-bold text-gray-800">
                  {profile?.first_name} {profile?.last_name}
                </h2>
                <p className="text-gray-500">@{profile?.username}</p>
                <div className="flex items-center gap-2 mt-1">
                  <Shield size={14} className="text-purple-600" />
                  <span className="text-sm text-purple-600">
                    {profile?.is_superuser ? 'Administrator' : profile?.is_staff ? 'Staff' : 'User'}
                  </span>
                </div>
              </div>
            </div>

            <div className="space-y-4">
              <div>
                <label className="block text-sm font-medium text-gray-500 mb-2">First Name</label>
                {editMode ? (
                  <input
                    type="text"
                    value={form.first_name}
                    onChange={(e) => setForm({ ...form, first_name: e.target.value })}
                    className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 outline-none"
                  />
                ) : (
                  <p className="text-gray-800 font-medium">{profile?.first_name || 'Not set'}</p>
                )}
              </div>

              <div>
                <label className="block text-sm font-medium text-gray-500 mb-2">Last Name</label>
                {editMode ? (
                  <input
                    type="text"
                    value={form.last_name}
                    onChange={(e) => setForm({ ...form, last_name: e.target.value })}
                    className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 outline-none"
                  />
                ) : (
                  <p className="text-gray-800 font-medium">{profile?.last_name || 'Not set'}</p>
                )}
              </div>

              <div>
                <label className="block text-sm font-medium text-gray-500 mb-2">Email Address</label>
                {editMode ? (
                  <input
                    type="email"
                    value={form.email}
                    onChange={(e) => setForm({ ...form, email: e.target.value })}
                    className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 outline-none"
                  />
                ) : (
                  <div className="flex items-center gap-2">
                    <Mail size={16} className="text-gray-400" />
                    <p className="text-gray-800 font-medium">{profile?.email || 'Not set'}</p>
                  </div>
                )}
              </div>

              <div>
                <label className="block text-sm font-medium text-gray-500 mb-2">Phone Number</label>
                {editMode ? (
                  <input
                    type="text"
                    value={form.phone_number}
                    onChange={(e) => setForm({ ...form, phone_number: e.target.value })}
                    className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 outline-none"
                  />
                ) : (
                  <div className="flex items-center gap-2">
                    <Phone size={16} className="text-gray-400" />
                    <p className="text-gray-800 font-medium">{profile?.phone_number || 'Not set'}</p>
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>

        <div className="space-y-6">
          <div className="bg-white p-6">
            <h3 className="font-semibold text-gray-800 mb-4">Account Information</h3>
            <div className="space-y-3">
              <div className="flex justify-between">
                <span className="text-gray-500">Username</span>
                <span className="font-medium text-gray-800">{profile?.username}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-gray-500">User ID</span>
                <span className="font-medium text-gray-800">#{profile?.id}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-gray-500">Joined</span>
                <span className="font-medium text-gray-800">
                  {profile?.date_joined ? new Date(profile.date_joined).toLocaleDateString() : 'N/A'}
                </span>
              </div>
            </div>
          </div>

          <div className="bg-white p-6">
            <h3 className="font-semibold text-gray-800 mb-4">Account Type</h3>
            <div className="space-y-2">
              <div className="flex items-center gap-2">
                <div className={`w-3 h-3 rounded-full ${profile?.is_superuser ? 'bg-purple-500' : profile?.is_staff ? 'bg-blue-500' : 'bg-green-500'}`}></div>
                <span className="text-gray-700">
                  {profile?.is_superuser ? 'Super Administrator' : profile?.is_staff ? 'Staff Member' : 'Regular User'}
                </span>
              </div>
              {profile?.is_superuser && (
                <p className="text-sm text-gray-500">Full access to all system features</p>
              )}
              {profile?.is_staff && !profile?.is_superuser && (
                <p className="text-sm text-gray-500">Access to admin panel and staff features</p>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}