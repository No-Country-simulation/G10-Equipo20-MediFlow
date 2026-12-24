export async function confirmAction(
  title: string,
  text: string,
  confirmButtonText: string,
  danger = false,
): Promise<boolean> {
  const { default: Swal } = await import("sweetalert2");
  const result = await Swal.fire({
    titleText: title,
    text,
    confirmButtonText,
    cancelButtonText: "Cancelar",
    showCancelButton: true,
    focusCancel: true,
    buttonsStyling: false,
    customClass: { confirmButton: danger ? "danger" : "primary", cancelButton: "secondary" },
  });
  return result.isConfirmed;
}
