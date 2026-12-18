import pandas as pd
from typing import Dict, Any, List, Tuple
from datetime import datetime
from src.logic.formato import porcentaje

class FinancialAnalytics:
    def __init__(self, data: List[Dict[str, Any]], meta_config: List[List[str]] = None):
        """
        Inicializa la clase con los datos crudos y config de meta opcional.
        """
        self.df = self.create_dataframe(data)
        self.meta_config = meta_config

    def create_dataframe(self, data: List[Dict[str, Any]]) -> pd.DataFrame:
        """Crea y preprocesa el DataFrame asegurando columnas críticas."""
        df = pd.DataFrame(data)
        
        if df.empty:
            return pd.DataFrame(columns=[
                'Fecha_Movimiento', 'Monto', 'Categoría', 'Mes_Año', 'Mes'
            ])

        if 'Monto' in df.columns:
            if df['Monto'].dtype == 'O':
                df['Monto'] = df['Monto'].astype(str).str.replace(',', '.', regex=False)
            df['Monto'] = pd.to_numeric(df['Monto'], errors='coerce').fillna(0.0)
        
        if 'Fecha_Movimiento' in df.columns:
            df['Fecha_Movimiento'] = pd.to_datetime(df['Fecha_Movimiento'], errors='coerce')

        # Ventas de activos (Paso 2c): plata que vuelve del ahorro, no un ingreso
        tipo_activo = df['Tipo_Activo'] if 'Tipo_Activo' in df.columns else pd.Series('', index=df.index)
        df['Es_Venta_Activo'] = (df['Monto'] > 0) & (tipo_activo.fillna('').astype(str).str.strip() != '') \
            if 'Monto' in df.columns else False

        if 'Mes_Año' in df.columns:
            df['Mes'] = df['Mes_Año']
        elif 'Fecha_Movimiento' in df.columns:
            df['Mes'] = df['Fecha_Movimiento'].dt.to_period('M').astype(str)
        else:
            df['Mes'] = "Desconocido"

        return df

    def calculate_basic_metrics(self) -> Dict[str, float]:
        return self._cuentas(self.df)

    def _cuentas(self, df: pd.DataFrame) -> Dict[str, float]:
        """La cuenta del ahorro, en un solo lugar (tarjetas, tasa, meta y tabla mensual):
          ahorro    = ingresos - gastos         (todo lo que no gastaste)
          invertido = compras de activos - ventas de activos
          balance   = ahorro - invertido        (lo que quedó líquido)
        Las ventas de activos no son ingresos y las compras no son gastos."""
        if df.empty:
            return {'ingresos': 0.0, 'gastos': 0.0, 'ahorro': 0.0, 'invertido': 0.0, 'balance': 0.0}

        es_venta = df['Es_Venta_Activo']
        ingresos = df[(df['Monto'] > 0) & ~es_venta]['Monto'].sum()
        negativos = df[df['Monto'] < 0]
        es_inversion = negativos['Categoría'] == 'Ahorro e Inversion'
        gastos = negativos[~es_inversion]['Monto'].abs().sum()
        invertido = negativos[es_inversion]['Monto'].abs().sum() - df[es_venta]['Monto'].sum()
        ahorro = ingresos - gastos

        return {
            'ingresos': float(ingresos),
            'gastos': float(gastos),
            'ahorro': float(ahorro),
            'invertido': float(invertido),
            'balance': float(ahorro - invertido),
        }

    def _ingresos_mask(self) -> pd.Series:
        """Montos positivos que son ingresos de verdad (no ventas de dólares, CEDEARs o cripto)."""
        return (self.df['Monto'] > 0) & ~self.df['Es_Venta_Activo']

    def calculate_health_kpi(self, ingresos: float, ahorro: float) -> Tuple[float, str, str]:
        """Tasa de ahorro = ahorro / ingresos (ahorro = ingresos - gastos, ver _cuentas)."""
        if ingresos == 0:
            return 0.0, "ALERTA", "⚠️ Sin ingresos registrados."

        rate = ahorro / ingresos
        pct = rate * 100

        if rate > 0.2:
            return pct, "SALUDABLE", f"✅ SALUDABLE: Tasa de ahorro del {porcentaje(rate, 1)}."
        else:
            return pct, "ALERTA", f"⚠️ ALERTA: Ahorro bajo ({porcentaje(rate, 1)}). Ideal > 20 %."

    def calculate_meta_status(self, balance_acumulado: float) -> Dict[str, Any]:
        """
        Calcula estado meta basado en self.meta_config o default.
        Format expected: [[Name], [Amount], [DateString]]
        """
        # Default / Fallback
        target_name = "Meta General"
        target_amount = 0.0
        target_date_obj = None

        if self.meta_config:
            try:
                # 🛡️ ROBUST PARSING: Flatten & Filter
                # Convert list of lists (or sparse matrix) to single list of valid values
                # Handles: [['A'], ['B']] OR [['A', 'B']] OR [['', '', 'A']]
                flat_data = []
                for row in self.meta_config:
                    for cell in row:
                        if cell and str(cell).strip():
                            flat_data.append(str(cell).strip())
                
                if len(flat_data) >= 2:
                    target_name = flat_data[0]
                    # Limpiar símbolos de moneda
                    amount_str = flat_data[1].replace('$','').replace(',','')
                    target_amount = float(amount_str)
                    
                    if len(flat_data) > 2:
                        date_str = flat_data[2]
                        target_date_obj = pd.to_datetime(date_str).to_pydatetime()
            except Exception as e:
                print(f"Error parsing meta config: {e}")

        # Si no hay config válida, usar placeholders seguros
        if target_amount == 0:
            return {
                "nombre": "Sin Meta Configurada",
                "meta_objetivo": 1.0, 
                "progreso_pct": 0.0,
                "monto_faltante": 0.0,
                "superavit": 0.0,
                "dias_restantes": 0,
                "fecha_objetivo": None,
                "ahorro_mensual_necesario": 0.0
            }

        progreso_pct = min(balance_acumulado / target_amount, 1.0)
        faltante = max(target_amount - balance_acumulado, 0)
        superavit = max(balance_acumulado - target_amount, 0)
        
        dias_restantes = 0
        ahorro_mensual = 0.0
        
        if target_date_obj:
            now = datetime.now()
            dias_restantes = (target_date_obj - now).days
            
            if dias_restantes > 0 and faltante > 0:
                meses_restantes = dias_restantes / 30
                ahorro_mensual = faltante / meses_restantes

        return {
            "nombre": target_name,
            "meta_objetivo": target_amount,
            "progreso_pct": progreso_pct,
            "monto_faltante": faltante,
            "superavit": superavit,
            "dias_restantes": dias_restantes,
            "fecha_objetivo": target_date_obj,
            "ahorro_mensual_necesario": ahorro_mensual
        }

    def get_top_expenses(self) -> pd.DataFrame:
        if self.df.empty:
            return pd.DataFrame(columns=['Categoría', 'Monto'])

        gastos_df = self.df[(self.df['Monto'] < 0) & (self.df['Categoría'] != 'Ahorro e Inversion')].copy()
        gastos_df['Monto'] = gastos_df['Monto'].abs()
        
        top_expenses = gastos_df.groupby('Categoría')['Monto'].sum().reset_index()
        top_expenses = top_expenses.sort_values('Monto', ascending=False)
        
        return top_expenses

    def get_monthly_evolution_table(self) -> pd.DataFrame:
        """Por mes, con la misma cuenta que las tarjetas (_cuentas)."""
        columnas = ['Mes', 'Ingresos', 'Gastos', 'Ahorro', 'Balance']
        if self.df.empty:
            return pd.DataFrame(columns=columnas)
        filas = []
        for mes, grupo in self.df.groupby('Mes'):
            c = self._cuentas(grupo)
            filas.append({'Mes': mes, 'Ingresos': c['ingresos'], 'Gastos': c['gastos'],
                          'Ahorro': c['ahorro'], 'Balance': c['balance']})
        return pd.DataFrame(filas, columns=columnas).sort_values('Mes').reset_index(drop=True)

    def get_expense_distribution(self) -> pd.DataFrame:
        return self.get_top_expenses()

    def get_fiscal_summary(self) -> Dict[str, float]:
        if self.df.empty:
            return {"total_facturado": 0.0, "impuestos_pagados": 0.0}

        total_facturado = self.df[self._ingresos_mask()]['Monto'].sum()
        
        df_neg = self.df[self.df['Monto'] < 0]
        mask_impuestos = df_neg['Categoría'].astype(str).str.contains('Impuesto|Monotributo|IIBB', case=False, regex=True)
        impuestos_pagados = df_neg[mask_impuestos]['Monto'].abs().sum()
        
        return {
            "total_facturado": float(total_facturado),
            "impuestos_pagados": float(impuestos_pagados)
        }

    def get_recent_transactions(self, n: int = 100) -> pd.DataFrame:
        if self.df.empty:
            return pd.DataFrame()
        # Más nuevo primero; dentro del mismo día, el último cargado arriba (el recién guardado se ve primero)
        columnas = [c for c in ('Fecha_Movimiento', 'Fecha_Registro') if c in self.df.columns]
        return self.df.sort_values(columnas, ascending=False, kind="stable").head(n)
