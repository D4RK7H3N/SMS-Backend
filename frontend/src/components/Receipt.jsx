import { forwardRef } from 'react'
import { Printer } from 'lucide-react'
import { useSchoolConfig } from '../contexts/SchoolConfigContext'

const Receipt = forwardRef(({ data, type = 'thermal' }, ref) => {
  const { config } = useSchoolConfig()
  const now = new Date()
  const formattedDate = now.toLocaleDateString('en-PH', {
    year: 'numeric',
    month: 'long',
    day: 'numeric',
  })
  const formattedTime = now.toLocaleTimeString('en-PH', {
    hour: '2-digit',
    minute: '2-digit',
  })

  const schoolName = data?.schoolName || config?.school_name?.toUpperCase() || 'MANAGEMENT SYSTEM'
  const schoolAddress = data?.schoolAddress || (config ? [config.address_line1, config.city, config.province].filter(Boolean).join(', ') : 'Philippines')
  const schoolContact = data?.schoolContact || config?.phone_number || 'N/A'

  const handlePrint = () => {
    window.print()
  }

  if (type === 'official') {
    return (
      <div className="hiddenprint">
        <button
          onClick={handlePrint}
          className="fixed bottom-6 right-6 bg-blue-600 hover:bg-blue-700 text-white px-4 py-3 rounded-full shadow-lg flex items-center gap-2 z-50"
        >
          <Printer size={20} />
          Print Official Receipt
        </button>
        <div ref={ref} className="official-receipt print-longbond">
          <div className="flex items-start justify-between mb-8">
            <div className="w-20 h-20 border-2 border-gray-400 rounded-full flex items-center justify-center">
              <span className="text-xs text-center text-gray-500">School<br />Seal</span>
            </div>
            <div className="text-center flex-1 px-4">
              <h1 className="text-lg font-bold">{schoolName}</h1>
              <p className="text-xs">{schoolAddress}</p>
              <p className="text-xs">{schoolContact}</p>
            </div>
            <div className="w-20 h-20"></div>
          </div>

          <div className="text-center mb-6">
            <h2 className="text-xl font-bold underline">OFFICIAL RECEIPT</h2>
            <div className="flex justify-between mt-2 text-sm">
              <span>OR No.: <strong>{data?.receiptNo || 'N/A'}</strong></span>
              <span>Date: <strong>{formattedDate}</strong></span>
            </div>
          </div>

          <div className="mb-6 p-4 bg-gray-50 rounded-lg">
            <p><strong>Received from:</strong> {data?.studentName || 'N/A'}</p>
            <p><strong>LRN:</strong> {data?.lrn || 'N/A'}</p>
            {data?.gradeSection && <p><strong>Grade/Section:</strong> {data.gradeSection}</p>}
          </div>

          <table className="w-full border-collapse mb-6">
            <thead>
              <tr className="border-b-2 border-black">
                <th className="text-left py-2">Description</th>
                <th className="text-right py-2">Amount</th>
              </tr>
            </thead>
            <tbody>
              {data?.items?.map((item, index) => (
                <tr key={index} className="border-b border-gray-300">
                  <td className="py-2">{item.description}</td>
                  <td className="py-2 text-right">₱{item.amount.toLocaleString('en-PH', { minimumFractionDigits: 2 })}</td>
                </tr>
              ))}
              <tr className="font-bold border-t-2 border-black">
                <td className="py-3 text-right">TOTAL</td>
                <td className="py-3 text-right">₱{(data?.total || 0).toLocaleString('en-PH', { minimumFractionDigits: 2 })}</td>
              </tr>
            </tbody>
          </table>

          <div className="mb-6">
            <p><strong>Amount in Words:</strong> {data?.amountInWords || 'Zero Pesos Only'}</p>
            <p><strong>Payment Method:</strong> {data?.paymentMethod || 'Cash'}</p>
            {data?.tendered && (
              <>
                <p><strong>Amount Tendered:</strong> ₱{(data.tendered || 0).toLocaleString('en-PH', { minimumFractionDigits: 2 })}</p>
                <p><strong>Change:</strong> ₱{(data.change || 0).toLocaleString('en-PH', { minimumFractionDigits: 2 })}</p>
              </>
            )}
          </div>

          <div className="flex justify-between mt-12 pt-4">
            <div className="text-center w-40">
              <div className="border-b border-black h-8"></div>
              <p className="text-xs mt-1">Cashier Signature</p>
            </div>
            <div className="text-center w-40">
              <div className="border-b border-black h-8"></div>
              <p className="text-xs mt-1">Received By</p>
            </div>
            <div className="text-center w-40">
              <div className="border-b border-black h-8"></div>
              <p className="text-xs mt-1">Authorized Signature</p>
            </div>
          </div>

          <div className="mt-8 pt-4 border-t border-gray-300 text-center text-xs text-gray-500">
            <p>This official receipt is not valid for income tax deduction without BIR stamp.</p>
            <p>Please present this receipt when claiming documents or for any transaction inquiries.</p>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="hiddenprint">
      <button
        onClick={handlePrint}
        className="fixed bottom-6 right-6 bg-blue-600 hover:bg-blue-700 text-white px-4 py-3 rounded-full shadow-lg flex items-center gap-2 z-50"
      >
        <Printer size={20} />
        Print Receipt
      </button>
      <div ref={ref} className="receipt-paper print-receipt">
        <div className="text-center" style={{ borderBottom: '1px dashed #000', paddingBottom: '4px', marginBottom: '4px' }}>
          <strong style={{ fontSize: '12px' }}>{schoolName}</strong>
          <p style={{ fontSize: '9px', margin: '1px 0' }}>{schoolAddress}</p>
          <p style={{ fontSize: '9px', margin: '1px 0' }}>{schoolContact}</p>
        </div>

        <div className="text-center" style={{ padding: '3px 0', borderBottom: '1px dashed #000', marginBottom: '4px' }}>
          <strong style={{ fontSize: '11px' }}>OFFICIAL RECEIPT</strong>
        </div>

        <div style={{ fontSize: '10px', padding: '2px 0' }}>
          <div className="flex justify-between">
            <span>Receipt No.:</span>
            <span>{data?.receiptNo || 'N/A'}</span>
          </div>
          <div className="flex justify-between">
            <span>Date:</span>
            <span>{formattedDate}</span>
          </div>
          <div className="flex justify-between">
            <span>Time:</span>
            <span>{formattedTime}</span>
          </div>
          <div className="flex justify-between">
            <span>Cashier:</span>
            <span>{data?.cashierName || 'Admin'}</span>
          </div>
        </div>

        <div style={{ borderBottom: '1px dashed #000', paddingBottom: '3px', marginBottom: '3px' }}>
          <div className="flex justify-between" style={{ fontSize: '10px' }}>
            <span>Student:</span>
            <span>{data?.studentName || 'N/A'}</span>
          </div>
          <div className="flex justify-between" style={{ fontSize: '10px' }}>
            <span>LRN:</span>
            <span>{data?.lrn || 'N/A'}</span>
          </div>
        </div>

        <div style={{ fontSize: '10px' }}>
          {data?.items?.map((item, index) => (
            <div key={index} className="flex justify-between" style={{ padding: '1px 0' }}>
              <span style={{ flex: 1 }}>{item.description}</span>
              <span style={{ marginLeft: '8px' }}>₱{item.amount.toLocaleString('en-PH', { minimumFractionDigits: 2 })}</span>
            </div>
          ))}
        </div>

        <div style={{ borderTop: '1px dashed #000', borderBottom: '1px dashed #000', padding: '3px 0', marginTop: '3px' }}>
          <div className="flex justify-between font-bold" style={{ fontSize: '11px' }}>
            <span>TOTAL:</span>
            <span>₱{(data?.total || 0).toLocaleString('en-PH', { minimumFractionDigits: 2 })}</span>
          </div>
        </div>

        <div style={{ fontSize: '10px', padding: '2px 0' }}>
          <div className="flex justify-between">
            <span>Method:</span>
            <span>{data?.paymentMethod || 'Cash'}</span>
          </div>
          {data?.tendered && (
            <>
              <div className="flex justify-between">
                <span>Tendered:</span>
                <span>₱{(data.tendered || 0).toLocaleString('en-PH', { minimumFractionDigits: 2 })}</span>
              </div>
              <div className="flex justify-between">
                <span>Change:</span>
                <span>₱{(data.change || 0).toLocaleString('en-PH', { minimumFractionDigits: 2 })}</span>
              </div>
            </>
          )}
        </div>

        <div className="text-center" style={{ borderTop: '1px dashed #000', paddingTop: '4px', marginTop: '4px' }}>
          <p style={{ fontSize: '9px' }}>Thank you!</p>
          <p style={{ fontSize: '8px' }}>Please keep this receipt.</p>
        </div>
      </div>
    </div>
  )
})

export default Receipt