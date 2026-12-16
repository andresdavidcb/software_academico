"""Interfaz gráfica para ejecutar el reporte de reprobados."""

import threading
import tkinter as tk
from tkinter import messagebox

from generar_reporte_simat import GeneradorReportesSimat
from matriculas_masivas import MatriculadorMasivo
from reportar_reprobados import ReportadorReprobados
from simat.proceso import ProcesoSimat
from sincronizar_matriculas_sges import SincronizadorMatriculasSGES
from dotenv import load_dotenv
import os
load_dotenv()

ANCHO = 640
ALTO = 480
TITULO = f"PROCESOS ACADÉMICOS {os.getenv("NOMBRE_INSTITUCION")}"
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

        self.boton_sincronizar_sges = tk.Button(
            contenedor,
            text="Sincronizar matriculas SGES",
            width=25,
            command=self._sincronizar_matriculas_sges,
        )
        self.boton_sincronizar_sges.pack(pady=10)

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
        self._iniciar_proceso(GeneradorReportesSimat())

    def _sincronizar_matriculas_sges(self) -> None:
        self._iniciar_proceso(SincronizadorMatriculasSGES())

    def _iniciar_proceso(self, proceso: object, mensaje_final: str = "") -> None:
        """Deshabilita la ventana y ejecuta el proceso en segundo plano."""
        self._configurar_botones(tk.DISABLED)
        threading.Thread(
            target=self._ejecutar_proceso,
            args=(proceso, mensaje_final),
            daemon=True,
        ).start()

    def _ejecutar_proceso(self, proceso: object, mensaje_final: str = "") -> None:
        try:
            proceso.ejecutar(esperar_enter=False)
        except (Exception, SystemExit):
            self.after(0, self._mostrar_error)
        else:
            self.after(
                0,
                messagebox.showinfo,
                "Proceso finalizado",
                "El procedimiento se realizó correctamente",
            )
        finally:
            self.after(0, self._reactivar_botones)

    def _mostrar_error(self) -> None:
        messagebox.showerror(
            "Error", "Ops, algo salió mal, intento de nuevo más tarde!"
        )

    def _configurar_botones(self, estado: str) -> None:
        for boton in (
            self.boton_reportar,
            self.boton_matriculas,
            self.boton_reportes_simat,
            self.boton_sincronizar_sges,
        ):
            boton.config(state=estado)

    def _reactivar_botones(self) -> None:
        self._configurar_botones(tk.NORMAL)


def main() -> None:
    InterfazReporte().mainloop()


if __name__ == "__main__":
    main()
