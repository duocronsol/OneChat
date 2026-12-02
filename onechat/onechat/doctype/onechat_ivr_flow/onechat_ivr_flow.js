frappe.ui.form.on('OneChat IVR Flow', {
  refresh(frm) {
    if (!frm.is_new() && !frm.is_dirty()) {
      frm.add_custom_button(__('Publish IVR definition'), async () => {
        await frm.call('publish')
        await frm.reload_doc()
        frappe.show_alert({ message: __('IVR definition published (calling runtime not enabled)'), indicator: 'green' })
      })
    }
  },
})
