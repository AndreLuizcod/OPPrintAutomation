# OP Print Automation 0.5

Fluxo nesting a nesting: conferir → gravar o `#` nas OPs → imprimir → próximo.

## Como funciona
1. Em **Processar PDFs**, selecione os nestings do Lantek (vários de uma vez; o app ordena
   pelo número do arquivo: 2, 3, ... 10, 11) e as OPs do Protheus (uma pasta **ou** o(s) PDF(s)).
2. **Analisar** monta a sequência. O PDF de OPs pode ter centenas de páginas: o app localiza a
   **página** de cada OP e só carimba/imprime essa página.
3. Para cada nesting, na ordem, a tela mostra a conferência (`#`, referência, OP, quantidades,
   situação). O botão azul **Gravar # e imprimir** faz, nesta ordem:
   - grava o `#` no topo da OP (campo Observações, à esquerda do Produto Pai);
   - imprime o nesting (paisagem);
   - imprime as OPs novas desse nesting (retrato);
   - registra no histórico e avança para o próximo nesting.

## Regras
- **Cada OP é impressa uma única vez dentro de cada espessura**, no primeiro nesting em que
  aparece. Nos nestings seguintes da mesma espessura ela aparece como `JÁ IMPRESSA`.
  Em outra espessura, a mesma folha pode ser impressa de novo.
- A espessura vem do cabeçalho do nesting (ex.: `2,70`).
- Se a mesma folha de OP serve a mais de um `#` na mesma espessura, todos os `#` são gravados nela
  (ex.: `#106 #107`). O número é alinhado à direita e nunca encosta no Produto Pai (testado com
  `#1`, `#106`, `#1234` e quatro números juntos).
- Números de OP com letras no fim (ex.: `I15644019NZ`) são aceitos.

## Conferências automáticas (avisos em laranja/vermelho)
- **OP não encontrada / em mais de uma página** (vermelho): fica de fora da impressão.
- **Total do nesting ≠ Qtd da OP**, **espessura da OP ≠ espessura do nesting** e
  **soma das chapas maior que o Total** (laranja): saem impressas, com aviso para você decidir.
- A coluna *Qtd* mostra `chapa → acumulado/total`; no último nesting da OP o acumulado deve
  fechar com o total (ex.: `6 → 12/38`).

## Prévia e cancelamento
- **Pré-visualizar** mostra, página por página, o nesting e as OPs já com o `#` gravado, como vão sair.
- **Gravar # e imprimir** abre essa mesma prévia: **Imprimir** confirma, **Cancelar** não imprime nada e
  o nesting continua pendente.
- Durante a impressão há uma janela com **Cancelar**; o nesting cancelado não entra no histórico.
  Folhas que já foram para a impressora podem sair (limpe a fila do Windows se precisar).
- **Cancelar análise** interrompe a leitura dos PDFs enquanto ela roda.

## Impressão
- Escolha a impressora em **Configurações** (fica salva). Cada nesting sai em 2 trabalhos:
  primeiro o nesting, depois as OPs.
- Marque *Somente gerar os PDFs* para testar sem gastar papel: os PDFs prontos ficam em
  `processados\AAAA-MM-DD_HHMMSS\` (ao lado das OPs). Recomendo rodar assim na primeira vez.
- **Pular** um nesting avisa que as OPs dele não serão impressas e que os próximos nestings da
  mesma espessura vão considerá-las como já impressas.
- O histórico (aba *Histórico*) vem de `processados\registro.jsonl`.

## Executar no Windows 10/11
Instale Python 3.11 ou superior e, nesta pasta:

```powershell
py -m pip install -r requirements.txt
py app.py
```

> Mudança em relação à 0.3: o PyMuPDF saiu; o app usa pdfplumber, pypdfium2, pypdf, reportlab e
> Pillow. Rode o `pip install -r requirements.txt` de novo.

## Atalhos (Windows)
- `executar.bat`: cria o ambiente na primeira vez e abre o app **sem a janela do CMD** (sem gerar .exe).
- `executar_com_console.bat`: igual, mas com o CMD aberto; use só para ver mensagens de erro.
- `build_exe.bat`: gera `dist\OPPrintAutomation\OPPrintAutomation.exe`.

## Criar executável manualmente
```powershell
py -m pip install pyinstaller
py -m PyInstaller --noconfirm --windowed --name OPPrintAutomation --icon logo.ico --add-data "logo.png;." app.py
```
(Não testado: se faltarem arquivos do pypdfium2 no executável, acrescente
`--collect-all pypdfium2 --collect-all pypdfium2_raw`.)
