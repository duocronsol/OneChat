// Client search only over already authorized issue projections. Never
// deduplicate by contact or replace the server-side permission boundary.
export function filterIssueRows(rows,query,status){
  const q=String(query||'').trim().toLowerCase()
  return (Array.isArray(rows)?rows:[]).filter(row=>
    (!status||row.status===status)&&(!q||[row.name,row.contact_name,row.subject,row.preview].some(v=>String(v||'').toLowerCase().includes(q))))
}
