"""Static scientific figures from the original condition summaries."""


def accuracy_curves(summary,output,problem_ids,phase_label='Development'):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    models=sorted({r['model'] for r in summary})
    languages={'en':'English question','bn':'Bengali question','te':'Telugu question'}
    fig,axes=plt.subplots(len(models),3,figsize=(10.8,3.15*len(models)),sharey=True,squeeze=False)
    styles=[('Same-language explanation','#2467a7','o','-'),('English explanation','#bb651d','s','--')]
    handles=[]
    for i,model in enumerate(models):
        for j,(language,title) in enumerate(languages.items()):
            ax=axes[i,j]
            reasoning_languages=[language]+(['en'] if language!='en' else [])
            for k,reasoning in enumerate(reasoning_languages):
                rows=sorted([r for r in summary if r['model']==model and r['language']==language and r['reasoning_language']==reasoning],key=lambda r:r['budget'])
                label,color,marker,linestyle=styles[k]
                means=[100*r['accuracy'] for r in rows]
                lower=[100*(r['accuracy']-r['accuracy_ci_low']) for r in rows]
                upper=[100*(r['accuracy_ci_high']-r['accuracy']) for r in rows]
                artist=ax.errorbar([r['budget'] for r in rows],means,yerr=[lower,upper],color=color,
                                   marker=marker,linestyle=linestyle,linewidth=1.4,markersize=4,capsize=2,label=label)
                if i==0 and j==1:
                    handles.append(artist)
            ax.set_title(title,fontsize=10)
            ax.set_xticks([0,2,4,8,16])
            ax.set_ylim(-2,102)
            ax.tick_params(labelsize=9)
            ax.grid(axis='y',alpha=.18)
            ax.spines[['top','right']].set_visible(False)
            ax.set_xlabel('Requested explanation steps',fontsize=9)
            if j==0:
                parameters='1.7' if '1.7' in model else '4'
                ax.set_ylabel(f'Qwen3 · {parameters} billion parameters\nNumerical accuracy (%)',fontsize=9)
    fig.suptitle(f'{phase_label} conditions · {problem_ids} shared problem IDs',fontsize=12,y=.99)
    fig.legend(handles,[s[0] for s in styles],loc='lower center',ncol=2,frameon=False,fontsize=9,bbox_to_anchor=(.5,.01))
    fig.tight_layout(rect=[0,.065,1,.955],h_pad=2)
    output.mkdir(parents=True,exist_ok=True)
    fig.savefig(output/'accuracy-curves.png',dpi=180,bbox_inches='tight')
    fig.savefig(output/'accuracy-curves.svg',bbox_inches='tight')
    plt.close(fig)
