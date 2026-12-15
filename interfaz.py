"""Interfaz gráfica para ejecutar el reporte de reprobados."""

import threading
import tkinter as tk
from tkinter import messagebox

from generar_reporte_simat import GeneradorReportesSimat
from matriculas_masivas import MatriculadorMasivo
from reportar_reprobados import ReportadorReprobados
from simat.proceso import ProcesoSimat

ANCHO = 640
ALTO = 480
TITULO = "Reporte de reprobados"
MENSAJE_CONFIRMACION = (
    "Está a punto de reprobar los estudiantes del año lectivo, una vez "
    "presione Sí el proceso se hará efectivo y no se podrán deshacer "
    "los cambios."
)


class InterfazReporte(tk.Tk):
    """Ventana principal del reporte de reprobados."""

    def __init__(self) -> None:
        super().__init__()
        self.title(TITULO)
        self.geometry(f"{ANCHO}x{ALTO}")
        self.resizable(False, False)

        contenedor = tk.Frame(self)
        contenedor.pack(expand=True)

        self.boton_reportar = tk.Button(
            contenedor,
            text="Reportar reprobados",
            width=25,
            command=self._confirmar_reporte,
        )
        self.boton_reportar.pack(pady=10)

        self.boton_matriculas = tk.Button(
            contenedor,
            text="Matrículas masivas",
            width=25,
            command=self._matriculas_masivas,
        )
        self.boton_matriculas.pack(pady=10)

        self.boton_reportes_simat = tk.Button(
            contenedor,
            text="Generar reportes SIMAT",
            width=25,
            command=self._generar_reportes_simat,
        )
        self.boton_reportes_simat.pack(pady=10)

    def _confirmar_reporte(self) -> None:
        respuesta = messagebox.askyesno(
            title="Confirmar reporte",
            message=MENSAJE_CONFIRMACION,
            icon=messagebox.WARNING,
            default=messagebox.NO,
        )
        if not respuesta:
            return

        self._iniciar_proceso(
            ReportadorReprobados(),
            "El reporte de reprobados finalizó. "
            "Revisa la consola para ver el detalle.",
        )

    def _matriculas_masivas(self) -> None:
        self._iniciar_proceso(
            MatriculadorMasivo(),
            "La automatización de matrículas masivas finalizó. "
            "Revisa la consola para ver el detalle.",
        )

    def _generar_reportes_simat(self) -> None:
        self._iniciar_proceso(
            GeneradorReportesSimat(),
            "La generación de reportes SIMAT finalizó. "
            "Revisa la consola para ver el detalle.",
        )

    def _iniciar_proceso(
        self, proceso: ProcesoSimat, mensaje_final: str
    ) -> None:
        """Deshabilita la ventana y ejecuta el proceso en segundo plano."""
        self.boton_reportar.config(state=tk.DISABLED)
        self.boton_matriculas.config(state=tk.DISABLED)
        self.boton_reportes_simat.config(state=tk.DISABLED)
        threading.Thread(
            target=self._ejecutar_proceso,
            args=(proceso, mensaje_final),
            daemon=True,
        ).start()

    def _ejecutar_proceso(
        self, proceso: ProcesoSimat, mensaje_final: str
    ) -> None:
        try:
            proceso.ejecutar(esperar_enter=False)
        except (Exception, SystemExit) as error:
            mensaje = str(error) or error.__class__.__name__
            self.after(0, self._mostrar_error, mensaje)
        else:
            self.after(
                0,
                messagebox.showinfo,
                "Proceso finalizado",
                mensaje_final,
            )
        finally:
            self.after(0, self._reactivar_botones)

    def _mostrar_error(self, mensaje: str) -> None:
        messagebox.showerror("Error", mensaje)

    def _reactivar_botones(self) -> None:
        self.boton_reportar.config(state=tk.NORMAL)
        self.boton_matriculas.config(state=tk.NORMAL)
        self.boton_reportes_simat.config(state=tk.NORMAL)


def main() -> None:
    InterfazReporte().mainloop()


if __name__ == "__main__":
    main()
