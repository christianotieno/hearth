# Hearth colours for the shell. Sourced at the end of ~/.zshrc by scripts/install-desktop.sh.
# The iTerm2 "Hearth" profile sets the 16 ANSI colours (cyan is copper); everything here points at
# those slots so prompt, ls, bat and fzf follow the terminal palette instead of their own themes.

# p10k (lean): applied before the first prompt, so these win over ~/.p10k.zsh.
typeset -g POWERLEVEL9K_OS_ICON_FOREGROUND=6
typeset -g POWERLEVEL9K_DIR_FOREGROUND=15
typeset -g POWERLEVEL9K_DIR_SHORTENED_FOREGROUND=8
typeset -g POWERLEVEL9K_DIR_ANCHOR_FOREGROUND=6
typeset -g POWERLEVEL9K_PROMPT_CHAR_OK_{VIINS,VICMD,VIVIS,VIOWR}_FOREGROUND=6
typeset -g POWERLEVEL9K_PROMPT_CHAR_ERROR_{VIINS,VICMD,VIVIS,VIOWR}_FOREGROUND=1
typeset -g POWERLEVEL9K_MULTILINE_FIRST_PROMPT_GAP_FOREGROUND=0
typeset -g POWERLEVEL9K_VCS_{CLEAN,UNTRACKED}_FOREGROUND=2
typeset -g POWERLEVEL9K_VCS_MODIFIED_FOREGROUND=3
typeset -g POWERLEVEL9K_STATUS_ERROR_FOREGROUND=1
typeset -g POWERLEVEL9K_COMMAND_EXECUTION_TIME_FOREGROUND=3
typeset -g POWERLEVEL9K_BACKGROUND_JOBS_FOREGROUND=6
typeset -g POWERLEVEL9K_TIME_FOREGROUND=8
# The wizard's git formatter hardcodes 256-colour codes; swap them for palette slots.
if (( $+functions[my_git_formatter] )); then
  () {
    local f=${functions[my_git_formatter]}
    f=${f//\%76F/%2F}; f=${f//\%178F/%3F}; f=${f//\%39F/%4F}; f=${f//\%196F/%1F}; f=${f//\%244F/%8F}
    functions[my_git_formatter]=$f
  }
fi

# hud, hud on, hud off: show or hide the desktop panels.
alias hud="/bin/zsh ${(q)${${(%):-%x}:A:h}}/hud.sh"

# bat: use the terminal's own ANSI colours (eza already does).
export BAT_THEME=ansi

# fzf: Hearth hex values (warm black, smoked selection, copper marks).
export FZF_DEFAULT_OPTS="--color=fg:#edebe4,bg:#0e0e0c,hl:#e2773d,fg+:#edebe4,bg+:#262521,hl+:#e2773d \
--color=info:#a3a199,prompt:#e2773d,pointer:#e2773d,marker:#e9a83a,spinner:#e2773d,header:#6c6a63 \
--color=border:#2e2d29,gutter:#0e0e0c,separator:#2e2d29,scrollbar:#6c6a63"
