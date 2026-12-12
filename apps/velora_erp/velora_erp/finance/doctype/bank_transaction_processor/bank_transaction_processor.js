velora.ui.form.on("Bank Transaction Processor", {refresh(frm) {
 frm.set_intro("Import bank statement lines, resolve coding exceptions, and submit to generate Payment and Receipt vouchers directly. Existing approval and posting controls apply. Enable Match Existing Posted Vouchers to adopt unique exact matches without generating duplicates.");
 if(frm.doc.generated_batch) frm.add_button("Open Legacy Bank Batch",()=>velora.navigate("Batch Bank Transaction",frm.doc.generated_batch));
 for(const kind of ["Payment","Receipt"]) if(Number(frm.doc.generated_count)>0) frm.add_button("View Generated "+kind+"s",()=>velora.navigate(kind,null,{source_doctype:"Bank Transaction Processor",source_document:frm.doc.name}));
}});
